"""Allowlisted engine choices and validated private dataset metadata."""

import logging
import re
from typing import Literal

from fastapi import APIRouter, Request
from onolys_api.external.gcs.blobs import BlobNotFoundError, BlobStore
from onolys_api.utils.error_codes import ErrorCode
from onolys_engine import MODEL_KINDS, ConfigError, Engine
from onolys_engine.support import find_model, resolve_preset
from onolys_eval.constants import DEFAULT_EVALUATION, IDENTIFIER_PATTERN
from onolys_eval.manifest import DatasetManifest, PublishedManifest, SessionManifest
from pydantic import BaseModel, ValidationError, create_model

from onolys_eval_backend.access import owned_upload
from onolys_eval_backend.constants import (
    CODING_TASK,
    DATASETS_PREFIX,
    DETECTION_TASK,
    MANIFEST_FILENAME,
    ModelKind,
    RunTask,
)
from onolys_eval_backend.errors import error
from onolys_eval_backend.logs import emit
from onolys_eval_backend.uploads.common import read_json

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/v1")
IDENTIFIER = re.compile(IDENTIFIER_PATTERN + r"\Z")


class EngineOption(BaseModel):
    """Evaluation available for a run, with its protocol version and required model kind."""
    id: str
    label: str
    engine: str
    model_kind: ModelKind
    config: str | None = None
    note: str | None = None
    prod: bool = False
    version: str | None = None


class TaskOption(BaseModel):
    """Run kind with the evaluations it takes and the model kinds it accepts."""
    id: RunTask
    label: str
    engines: list[str]
    model_kinds: list[ModelKind]


class TierOption(BaseModel):
    """Provider tier with selectable reasoning efforts and its default choice."""
    id: str
    efforts: list[str]
    default_effort: str


class ModelOption(BaseModel):
    """Configured model with token limits and the provider tiers available for runs."""
    id: str
    label: str
    kind: ModelKind
    context_tokens: int
    max_output_tokens: int
    tiers: list[TierOption]


class ComboSelection(BaseModel):
    """Model, tier, and reasoning effort choices used to fill the run form."""
    models: list[str]
    tiers: list[str]
    efforts: list[str]


class SelectionDefaults(BaseModel):
    """Production evaluation and model selection used to prefill a new run."""
    engines: list[str]
    selection: ComboSelection
    label: str


class OptionsResponse(BaseModel):
    """Evaluation and model choices with the recommended starting selection."""
    tasks: list[TaskOption]
    engines: list[EngineOption]
    models: list[ModelOption]
    defaults: SelectionDefaults


# Catalog entry: the manifest's descriptive fields (types, constraints, defaults) plus a count.
_CATALOG_FIELDS = (
    "dataset_id", "title", "license_note", "source_page", "miti_version", "label_scheme",
    "source_media", "transcript_origin", "labels_summary", "language", "overlaps_with",
)
DatasetMetadata = create_model(
    "DatasetMetadata",
    **{name: (info.annotation, info) for name, info in DatasetManifest.model_fields.items()
       if name in _CATALOG_FIELDS},
    session_count=(int, ...),
)


# Fields upload derives; the catalog API does not serve them.
PUBLISHED_ONLY_FIELDS = frozenset(
    PublishedManifest.model_fields.keys() - DatasetManifest.model_fields.keys())


class DatasetError(BaseModel):
    """A dataset entry the catalog could not load, with a safe failure reason."""
    dataset_id: str
    reason: str


class DatasetListResponse(BaseModel):
    """Published datasets alongside individual entries that could not be loaded."""
    datasets: list[DatasetMetadata]
    errors: list[DatasetError] = []


class DatasetSession(SessionManifest):
    """Manifest entry with an indicator that reference labels are available."""
    has_gold: bool


class DatasetDetail(DatasetManifest):
    """Published manifest metadata with label availability for each session."""
    sessions: list[DatasetSession]


def _upload(request: Request, upload_id: str) -> dict:
    """Check upload ownership and distinguish a missing upload from a storage outage."""
    try:
        upload = owned_upload(
            request.app.state.services.repository, upload_id, request.state.user_uid
        )
    except Exception as exc:
        error(
            ErrorCode.UPSTREAM_UNAVAILABLE,
            detail="requested upload lookup failed", exc=exc,
        )
    if upload is None:
        error(
            ErrorCode.NOT_FOUND, detail="requested upload is absent or not owned by the caller"
        )
    return upload


@router.get("/options", response_model=OptionsResponse, response_model_exclude_none=True)
def options(
    request: Request, mode: Literal["dataset", "upload"] = "dataset", upload_id: str | None = None,
) -> OptionsResponse:
    """List available evaluations, models, and reasoning settings with production defaults."""
    if mode == "upload" and upload_id is not None:
        _upload(request, upload_id)
    config = request.app.state.config
    services = request.app.state.services
    try:
        engines = []
        for name in Engine.evaluations():
            engine = Engine.load(name)
            allowed_pipeline = engine.allowed_pipeline
            if allowed_pipeline is None:
                raise ConfigError(f"Evaluation {name!r} has no model kind.")
            prod = name == DEFAULT_EVALUATION
            note = None
            if name == "miti-jev":
                note = (
                    "Classifier probabilities produce global ratings without reasons or evidence. This evaluation omits global rating caps and tips."  # noqa: E501
                )
            engines.append(EngineOption(
                id=name, label=name + (" (prod)" if prod else ""), engine=name,
                prod=prod, version=engine.protocol().version,
                model_kind=allowed_pipeline.model_kind,
                note=note,
            ))
        models = [ModelOption(
            id=m.id, label=m.label, kind=m.kind, context_tokens=m.context_tokens,
            max_output_tokens=m.max_output_tokens,
            tiers=[TierOption(id=t.id, efforts=list(t.efforts), default_effort=t.default_effort)
                   for t in m.tiers.values()],
        ) for m in services.models.values()]
        # Default combo = the `mid` route of the prod routes file (execution uses `routes_file`);
        # never advertise an unmapped or test selection.
        if config.default_preset.startswith("test-"):
            raise ValueError("Unavailable production selection")
        mid = resolve_preset(config.default_preset, services.prod_routes, {})[0]["mid"]
        provider, _, tier = mid.litellm_id.partition("/")
        model = find_model(services.models, provider, tier)
        effort = mid.extra_params.get("reasoning_effort")
        if model is None or effort not in model.tiers[tier].efforts:
            raise ValueError("Unavailable production selection")
        selection = ComboSelection(models=[model.id], tiers=[tier], efforts=[effort])
        label = f"{model.label} / {tier} / {effort} (prod)"
    except Exception as exc:
        # Configuration the app ships with is invalid; anything else is an unavailable store.
        invalid = isinstance(exc, ConfigError | ValueError | KeyError)
        error(
            ErrorCode.UPSTREAM_UNAVAILABLE,
            detail=f"engine options {'configuration invalid' if invalid else 'store unavailable'}",
            exc=exc,
        )
    defaults = SelectionDefaults(engines=[DEFAULT_EVALUATION], selection=selection, label=label)
    # Detection has no evaluation folder and no coder, so it needs no coder model kind.
    tasks = [
        TaskOption(id=CODING_TASK, label="Coding", engines=[e.id for e in engines],
                   model_kinds=sorted({e.model_kind for e in engines})),
        TaskOption(id=DETECTION_TASK, label="Clinician detection", engines=[],
                   model_kinds=list(MODEL_KINDS)),
    ]
    return OptionsResponse(
        tasks=tasks, engines=engines, models=models,
        defaults=defaults,
    )


class DatasetInvalid(ValueError):
    """A catalog problem whose message is fixed text, safe to show and log."""


def failure_reason(exc: Exception) -> str:
    """Short reason with no manifest content (pydantic messages echo input values)."""
    if isinstance(exc, ValidationError):
        found = "; ".join(
            f"{'.'.join(str(p) for p in e['loc']) or '<root>'}: {e['type']}" for e in exc.errors()
        )
        return f"ValidationError: {found}"
    if isinstance(exc, DatasetInvalid):
        return f"DatasetInvalid: {exc}"
    return type(exc).__name__


def log_failure(exc: Exception, dataset_id: str | None) -> str:
    """Log the failure code and class; return the reason for the catalog response."""
    emit(
        logger,
        "dataset_catalog_failed",
        logging.ERROR,
        dataset_id=dataset_id if dataset_id and IDENTIFIER.fullmatch(dataset_id) else None,
        exc=exc,
    )
    return failure_reason(exc)


def read_dataset(bucket: BlobStore, dataset_id: str) -> PublishedManifest:
    """Validate both the dataset metadata and its identity against the bucket directory."""
    manifest = PublishedManifest.model_validate(
        read_json(bucket, f"{DATASETS_PREFIX}{dataset_id}/{MANIFEST_FILENAME}")
    )
    if manifest.dataset_id != dataset_id:
        raise DatasetInvalid("Dataset identity mismatch")
    return manifest


def dataset_gold_hashes(bucket: BlobStore, manifest: PublishedManifest) -> dict[str, str | None]:
    """List labeled sessions and their published hashes, if available."""
    if "gold_sha256" in manifest.model_fields_set:
        return dict(manifest.gold_sha256)

    # Older manifests omitted the map, so discover gold by object presence for those only.
    prefix = f"{DATASETS_PREFIX}{manifest.dataset_id}/"
    objects = set(bucket.list_keys(prefix))
    return {session.session_id: None for session in manifest.sessions
            if f"{prefix}{session.session_id}/gold.json" in objects}


@router.get("/datasets", response_model=DatasetListResponse)
def datasets(request: Request) -> DatasetListResponse:
    """List published datasets and identify catalog entries that could not be loaded."""
    try:
        bucket = request.app.state.services.datasets
        keys = sorted(bucket.list_keys(DATASETS_PREFIX))
    except Exception as exc:
        error(
            ErrorCode.UPSTREAM_UNAVAILABLE,
            detail=f"dataset listing under {DATASETS_PREFIX} failed",
            exc=exc,
        )
    manifests, errors = [], []
    for path in keys:
        parts = path.split("/")
        if len(parts) != 3 or parts[2] != MANIFEST_FILENAME:
            continue
        dataset_id = parts[1]
        try:
            if not IDENTIFIER.fullmatch(dataset_id):
                raise DatasetInvalid("Invalid dataset identity")
            manifest = read_dataset(bucket, dataset_id)
            manifests.append(DatasetMetadata(
                **manifest.model_dump(exclude={"sessions"}),
                session_count=len(manifest.sessions),
            ))
        except Exception as exc:
            errors.append(DatasetError(dataset_id=dataset_id, reason=log_failure(exc, dataset_id)))
    return DatasetListResponse(datasets=manifests, errors=errors)


@router.get("/datasets/{dataset_id}", response_model=DatasetDetail)
def dataset_detail(request: Request, dataset_id: str) -> DatasetDetail:
    """Show the sessions in a published dataset and which have reference labels."""
    if not IDENTIFIER.fullmatch(dataset_id):
        error(
            ErrorCode.NOT_FOUND,
            detail=f"a {len(dataset_id)}-char dataset id is not a valid identifier",
        )
    try:
        bucket = request.app.state.services.datasets
        manifest = read_dataset(bucket, dataset_id)
        labeled = dataset_gold_hashes(bucket, manifest)
        sessions = [DatasetSession(
            **session.model_dump(),
            has_gold=session.session_id in labeled,
        ) for session in manifest.sessions]
        return DatasetDetail(
            **manifest.model_dump(exclude={"sessions", *PUBLISHED_ONLY_FIELDS}), sessions=sessions)
    except BlobNotFoundError:
        error(ErrorCode.NOT_FOUND, detail="requested dataset has no published manifest")
    except Exception as exc:
        error(
            ErrorCode.UPSTREAM_UNAVAILABLE,
            detail="requested dataset could not be read", exc=exc,
        )
