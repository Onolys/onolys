"""Allowlisted engine choices and validated private dataset metadata."""

import logging
import re
from typing import Literal

from fastapi import APIRouter, Request
from onolys_api.external.gcs.blobs import BlobNotFoundError, BlobStore
from onolys_api.utils.constants import TRANSCRIPT_MAX_SPEAKERS, TRANSCRIPT_MIN_WORDS
from onolys_api.utils.error_codes import ErrorCode
from onolys_engine import (
    CLINICIAN_DETECTION_PIPELINE,
    MAX_CHANGE_GOAL_CHARS,
    MODEL_KINDS,
    ConfigError,
    Engine,
    Transcript,
)
from onolys_engine.support import find_model, resolve_preset
from onolys_eval.constants import (
    DATASET_AUDIO,
    DATASET_GOLD,
    DATASET_TRANSCRIPT,
    DEFAULT_EVALUATION,
    IDENTIFIER_PATTERN,
)
from onolys_eval.gold import CountId
from onolys_eval.manifest import DatasetManifest, PublishedManifest, SessionManifest
from pydantic import BaseModel, ValidationError, create_model

from onolys_eval_backend.access import owned_upload
from onolys_eval_backend.constants import (
    CODING_TASK,
    DATASET_PREVIEW_TURN_CHARS,
    DATASET_PREVIEW_TURNS,
    DATASETS_PREFIX,
    DETECTION_TASK,
    MANIFEST_FILENAME,
    SIGNED_URL_TTL_S,
    ModelKind,
    RunTask,
)
from onolys_eval_backend.errors import error
from onolys_eval_backend.eval_sessions import SessionSource, resolve_gold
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
    supported_tasks=(list[RunTask], ...),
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
    """Manifest entry with its reference labels and run availability."""
    has_gold: bool
    supported_tasks: list[RunTask]


class DatasetDetail(DatasetManifest):
    """Published manifest metadata with label availability for each session."""
    sessions: list[DatasetSession]


class PreviewRecording(BaseModel):
    """A short-lived player URL and the title of its source session."""
    title: str
    url: str


class PreviewTurn(BaseModel):
    """Published transcript text and the human behavior codes for this turn, if labeled."""
    id: str
    speaker: str
    role: Literal["clinician", "client"] | None
    text: str
    truncated: bool
    codes: list[CountId] | None


class PreviewTranscript(BaseModel):
    """One bounded excerpt from a published transcript."""
    title: str
    turns: list[PreviewTurn]


class DatasetPreview(BaseModel):
    """Published sample recording and transcript, where available."""
    recording: PreviewRecording | None
    transcript: PreviewTranscript | None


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
        detector = Engine.load(CLINICIAN_DETECTION_PIPELINE)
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
    tasks = [
        TaskOption(id=CODING_TASK, label="Coding", engines=[e.id for e in engines],
                   model_kinds=sorted({e.model_kind for e in engines})),
    ]
    if detector.should_detect_clinician(None):
        tasks.append(TaskOption(
            id=DETECTION_TASK, label="Clinician detection", engines=[],
            model_kinds=list(MODEL_KINDS),
        ))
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


def dataset_gold_hashes(
    bucket: BlobStore, manifest: PublishedManifest, objects: set[str] | None = None,
) -> dict[str, str | None]:
    """List labeled sessions and their published hashes, if available."""
    if "gold_sha256" in manifest.model_fields_set:
        return dict(manifest.gold_sha256)

    # Older manifests omitted the map, so discover gold by object presence for those only.
    prefix = f"{DATASETS_PREFIX}{manifest.dataset_id}/"
    if objects is None:
        objects = set(bucket.list_keys(prefix))
    return {session.session_id: None for session in manifest.sessions
            if f"{prefix}{session.session_id}/{DATASET_GOLD}" in objects}


def _session_tasks(
    manifest: PublishedManifest, session: SessionManifest, objects: set[str],
) -> list[RunTask]:
    """Use published validation, or fall back to transcript presence for unindexed sessions."""
    prefix = f"{DATASETS_PREFIX}{manifest.dataset_id}/{session.session_id}"
    if f"{prefix}/{DATASET_TRANSCRIPT}" not in objects:
        return []
    if len(session.change_goal) > MAX_CHANGE_GOAL_CHARS:
        return []
    if manifest.session_inputs is None:
        return [CODING_TASK, DETECTION_TASK]
    facts = manifest.session_inputs[session.session_id]
    if facts.words < TRANSCRIPT_MIN_WORDS or facts.speakers > TRANSCRIPT_MAX_SPEAKERS:
        return []
    return facts.tasks


@router.get("/datasets", response_model=DatasetListResponse)
def datasets(request: Request) -> DatasetListResponse:
    """List published datasets and identify catalog entries that could not be loaded."""
    try:
        bucket = request.app.state.services.datasets
        keys = set(bucket.list_keys(DATASETS_PREFIX))
    except Exception as exc:
        error(
            ErrorCode.UPSTREAM_UNAVAILABLE,
            detail=f"dataset listing under {DATASETS_PREFIX} failed",
            exc=exc,
        )
    manifests, errors = [], []
    for path in sorted(keys):
        parts = path.split("/")
        if len(parts) != 3 or parts[2] != MANIFEST_FILENAME:
            continue
        dataset_id = parts[1]
        try:
            if not IDENTIFIER.fullmatch(dataset_id):
                raise DatasetInvalid("Invalid dataset identity")
            manifest = read_dataset(bucket, dataset_id)
            tasks = {
                task
                for session in manifest.sessions
                for task in _session_tasks(manifest, session, keys)
            }
            manifests.append(DatasetMetadata(
                **manifest.model_dump(include=set(_CATALOG_FIELDS)),
                session_count=len(manifest.sessions),
                supported_tasks=[task for task in (CODING_TASK, DETECTION_TASK) if task in tasks],
            ))
        except Exception as exc:
            errors.append(DatasetError(dataset_id=dataset_id, reason=log_failure(exc, dataset_id)))
    return DatasetListResponse(datasets=manifests, errors=errors)


def _require_dataset_id(dataset_id: str) -> None:
    """Reject invalid bucket path components before reading a requested dataset."""
    if not IDENTIFIER.fullmatch(dataset_id):
        error(
            ErrorCode.NOT_FOUND,
            detail=f"a {len(dataset_id)}-char dataset id is not a valid identifier",
        )


@router.get("/datasets/{dataset_id}", response_model=DatasetDetail)
def dataset_detail(request: Request, dataset_id: str) -> DatasetDetail:
    """Show the sessions in a published dataset and which have reference labels."""
    _require_dataset_id(dataset_id)
    try:
        bucket = request.app.state.services.datasets
        manifest = read_dataset(bucket, dataset_id)
        objects = set(bucket.list_keys(f"{DATASETS_PREFIX}{dataset_id}/"))
        labeled = dataset_gold_hashes(bucket, manifest, objects)
        sessions = [DatasetSession(
            **session.model_dump(),
            has_gold=session.session_id in labeled,
            supported_tasks=_session_tasks(manifest, session, objects),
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


def _transcript_preview(
    bucket: BlobStore, manifest: PublishedManifest, objects: set[str],
) -> tuple[str | None, PreviewTranscript | None]:
    """Choose a transcript excerpt and keep its session ID to pair it with the recording."""
    prefix = f"{DATASETS_PREFIX}{manifest.dataset_id}/"
    hashes = dataset_gold_hashes(bucket, manifest, objects)
    candidates = [
        session for session in manifest.sessions
        if f"{prefix}{session.session_id}/{DATASET_TRANSCRIPT}" in objects
    ]
    if not candidates:
        return None, None
    indexed = manifest.session_inputs
    session = max(candidates, key=lambda candidate: (
        indexed is not None and indexed[candidate.session_id].has_line_labels,
        f"{prefix}{candidate.session_id}/{DATASET_GOLD}" in objects,
    ))
    base = f"{prefix}{session.session_id}"
    transcript_path = f"{base}/{DATASET_TRANSCRIPT}"
    transcript = Transcript.model_validate(read_json(bucket, transcript_path))
    gold_path = f"{base}/{DATASET_GOLD}"
    gold = resolve_gold(bucket, SessionSource(
        dataset_id=manifest.dataset_id, dataset_session_id=session.session_id,
        source="dataset", title=session.title, transcript_path=transcript_path,
        gold_path=gold_path if gold_path in objects and session.session_id in hashes else None,
        change_goal=session.change_goal, gold_sha256=hashes.get(session.session_id),
        coded_span=session.coded_span.model_dump() if session.coded_span else None,
    ), transcript, session.coded_span)
    labels = {row.turn_id: row.codes for row in (gold.utterance_codes or [])} if gold else {}
    first_label = next(
        (index for index, turn in enumerate(transcript.turns) if labels.get(turn.id)), 0
    )
    start = min(max(0, first_label - 2), max(0, len(transcript.turns) - DATASET_PREVIEW_TURNS))
    excerpt = PreviewTranscript(title=session.title, turns=[
        PreviewTurn(
            id=turn.id, speaker=turn.speaker, role=turn.role,
            text=turn.text[:DATASET_PREVIEW_TURN_CHARS],
            truncated=len(turn.text) > DATASET_PREVIEW_TURN_CHARS, codes=labels.get(turn.id),
        )
        for turn in transcript.turns[start:start + DATASET_PREVIEW_TURNS]
    ])
    return session.session_id, excerpt


@router.get("/datasets/{dataset_id}/preview", response_model=DatasetPreview)
def dataset_preview(request: Request, dataset_id: str) -> DatasetPreview:
    """Return an authorized snapshot without creating or enqueueing a run."""
    _require_dataset_id(dataset_id)
    try:
        bucket = request.app.state.services.datasets
        manifest = read_dataset(bucket, dataset_id)
        prefix = f"{DATASETS_PREFIX}{dataset_id}/"
        objects = set(bucket.list_keys(prefix))
        transcript_session_id, transcript = _transcript_preview(bucket, manifest, objects)
        recordings = []
        for session in manifest.sessions:
            key = f"{prefix}{session.session_id}/{DATASET_AUDIO}"
            media = session.source_media or manifest.source_media
            if key in objects and (session.audio_url or "audio" in media):
                recordings.append((session, key))
        selected = max(
            recordings, key=lambda item: item[0].session_id == transcript_session_id, default=None,
        )
        recording = None
        if selected:
            session, key = selected
            recording = PreviewRecording(
                title=session.title, url=bucket.signed_read_url(key, SIGNED_URL_TTL_S),
            )
        return DatasetPreview(recording=recording, transcript=transcript)
    except BlobNotFoundError:
        error(ErrorCode.NOT_FOUND, detail="requested dataset preview asset is unavailable")
    except Exception as exc:
        error(
            ErrorCode.UPSTREAM_UNAVAILABLE,
            detail="requested dataset preview could not be read", exc=exc,
        )
