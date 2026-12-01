"""Allowlisted engine choices and validated private dataset metadata."""

import logging
import re
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from onolys_api.data.blobs import BlobNotFoundError, BlobStore
from onolys_engine import ConfigError, Engine, find_model, resolve_preset
from onolys_eval.constants import ENDPOINTS, Endpoint
from onolys_eval.manifest import DatasetManifest, SessionManifest
from pydantic import BaseModel, ValidationError

from onolys_eval_backend.constants import ModelKind
from onolys_eval_backend.storage import read_json

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/v1")
IDENTIFIER = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")


class EngineOption(BaseModel):
    id: str
    endpoint: Endpoint
    label: str
    engine: str
    model_kind: ModelKind
    config: str | None = None
    prod: bool = False
    version: str | None = None


class TierOption(BaseModel):
    id: str
    efforts: list[str]
    default_effort: str


class ModelOption(BaseModel):
    id: str
    label: str
    kind: ModelKind
    context_tokens: int
    max_output_tokens: int
    tiers: list[TierOption]


class ComboSelection(BaseModel):
    models: list[str]
    tiers: list[str]
    efforts: list[str]


class SelectionDefaults(BaseModel):
    engines: list[str]
    selection: ComboSelection
    label: str


class ModeDefaults(BaseModel):
    dataset: SelectionDefaults
    upload: SelectionDefaults


class OptionsResponse(BaseModel):
    endpoints: list[Endpoint]
    engines: list[EngineOption]
    models: list[ModelOption]
    defaults: ModeDefaults


class DatasetMetadata(BaseModel):
    dataset_id: str
    endpoint: Endpoint
    title: str
    license_note: str
    source_page: str
    miti_version: Literal["4.2.1", "4.2", "4.0"] | None
    label_scheme: str | None = None
    source_media: list[Literal["audio", "video", "transcript"]]
    transcript_origin: Literal["human", "auto_captions", "translated", "stt_ours"] | None = None
    labels_summary: str | None = None
    language: str = "en"
    overlaps_with: list[dict[str, str]] = []
    session_count: int


class DatasetError(BaseModel):
    dataset_id: str
    reason: str


class DatasetListResponse(BaseModel):
    datasets: list[DatasetMetadata]
    errors: list[DatasetError] = []


class DatasetSession(SessionManifest):
    has_gold: bool


class DatasetDetail(DatasetManifest):
    sessions: list[DatasetSession]


def _upload(request: Request, upload_id: str) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", upload_id):
        raise HTTPException(404, "Upload not found.")
    try:
        upload = request.app.state.services.repository.get_upload(upload_id)
    except Exception:
        raise HTTPException(503, "Upload unavailable.") from None
    if upload is None:
        raise HTTPException(404, "Upload not found.")
    return upload


@router.get("/options", response_model=OptionsResponse, response_model_exclude_none=True)
def options(
    request: Request, mode: Literal["dataset", "upload"] = "dataset", upload_id: str | None = None,
    endpoint: Endpoint | None = None,
) -> OptionsResponse:
    if mode == "upload" and upload_id is not None:
        _upload(request, upload_id)
    config = request.app.state.config
    services = request.app.state.services
    try:
        engines = []
        for name, owner in ((n, ep) for ep, names in ENDPOINTS.items() for n in names):
            engine = Engine.load(name)
            combo = engine.combo
            if combo is None:
                raise ConfigError(f"Evaluation {name!r} has no model kind.")
            prod = name == config.prod_engine
            engines.append(EngineOption(
                id=name, endpoint=owner, label=name + (" (prod)" if prod else ""), engine=name,
                prod=prod, version=engine.protocol().version, model_kind=combo.model_kind,
            ))
        models = [ModelOption(
            id=m.id, label=m.label, kind=m.kind, context_tokens=m.context_tokens,
            max_output_tokens=m.max_output_tokens,
            tiers=[TierOption(id=t.id, efforts=list(t.efforts), default_effort=t.default_effort)
                   for t in m.tiers.values()],
        ) for m in services.models.values()]
        # Default combo = resolved `mid` route; never advertise an unmapped or test selection.
        if (config.prod_engine not in {e.id for e in engines}
                or config.default_preset.startswith("test-")):
            raise ValueError("Unavailable production selection")
        mid = resolve_preset(config.default_preset, services.routes)[0]["mid"]
        provider, _, tier = mid.litellm_id.partition("/")
        model = find_model(services.models, provider, tier)
        effort = mid.extra_params.get("reasoning_effort")
        if model is None or effort not in model.tiers[tier].efforts:
            raise ValueError("Unavailable production selection")
        selection = ComboSelection(models=[model.id], tiers=[tier], efforts=[effort])
        label = f"{model.label} / {tier} / {effort} (prod)"
    except Exception:
        raise HTTPException(503, "Engine options unavailable.") from None
    defaults = SelectionDefaults(engines=[config.prod_engine], selection=selection, label=label)
    return OptionsResponse(
        endpoints=list(ENDPOINTS), engines=_in_endpoint(engines, endpoint), models=models,
        defaults=ModeDefaults(dataset=defaults, upload=defaults),
    )


def _in_endpoint(items, endpoint):
    """Absent endpoint = all endpoints."""
    return items if endpoint is None else [i for i in items if i.endpoint == endpoint]


class DatasetInvalid(ValueError):
    """A catalog problem whose message is fixed text, safe to show and log."""


class CatalogFailure(Exception):
    """Log-safe stand-in for a catalog exception: type and locations, never input values."""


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
    """Log the failure with its traceback but only the safe reason as message; return the reason."""
    reason = failure_reason(exc)
    logger.exception(
        "dataset catalog failed",
        extra={"dataset_id": dataset_id, "error_type": type(exc).__name__, "reason": reason},
        exc_info=(CatalogFailure, CatalogFailure(reason), exc.__traceback__),
    )
    return reason


def read_dataset(bucket: BlobStore, dataset_id: str) -> DatasetManifest:
    """Validate both the dataset metadata and its identity against the bucket directory."""
    manifest = DatasetManifest.model_validate(
        read_json(bucket, f"datasets/{dataset_id}/manifest.json")
    )
    if manifest.dataset_id != dataset_id:
        raise DatasetInvalid("Dataset identity mismatch")
    return manifest


@router.get("/datasets", response_model=DatasetListResponse)
def datasets(request: Request, endpoint: Endpoint | None = None) -> DatasetListResponse:
    try:
        bucket = request.app.state.services.datasets
        keys = sorted(bucket.list_keys("datasets/"))
    except Exception as exc:
        log_failure(exc, None)
        raise HTTPException(503, "Dataset catalog unavailable.") from None
    manifests, errors = [], []
    for path in keys:
        parts = path.split("/")
        if len(parts) != 3 or parts[2] != "manifest.json":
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
    return DatasetListResponse(datasets=_in_endpoint(manifests, endpoint), errors=errors)


@router.get("/datasets/{dataset_id}", response_model=DatasetDetail)
def dataset_detail(request: Request, dataset_id: str) -> DatasetDetail:
    if not IDENTIFIER.fullmatch(dataset_id):
        raise HTTPException(404, "Dataset not found.")
    try:
        bucket = request.app.state.services.datasets
        manifest = read_dataset(bucket, dataset_id)
        objects = set(bucket.list_keys(f"datasets/{dataset_id}/"))
        sessions = [DatasetSession(
            **session.model_dump(),
            has_gold=f"datasets/{dataset_id}/{session.session_id}/gold.json" in objects,
        ) for session in manifest.sessions]
        return DatasetDetail(**manifest.model_dump(exclude={"sessions"}), sessions=sessions)
    except BlobNotFoundError:
        raise HTTPException(404, "Dataset not found.") from None
    except Exception as exc:
        log_failure(exc, dataset_id)
        raise HTTPException(503, "Dataset catalog unavailable.") from None
