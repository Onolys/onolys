"""Publish converted reference datasets to the private datasets bucket via ADC."""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from onolys_engine import (
    MAX_CHANGE_GOAL_CHARS,
    TRANSCRIPT_MAX_TURN_CHARS,
    TRANSCRIPT_MAX_TURNS,
    Engine,
    InputError,
    InvalidCodedSpan,
    SessionTooLong,
    Transcript,
)

from .canonical import canonical_sha256
from .constants import (
    CODING_TASK,
    DATASET_AUDIO,
    DATASET_GOLD,
    DATASET_TRANSCRIPT,
    DEFAULT_EVALUATION,
    DETECTION_TASK,
    UPLOAD_WORKERS,
)
from .convert import resolve_sessions
from .convert.base import label_coverage, load_mapping
from .fetch import default_cache, require_external_path
from .gold import Gold, load_gold
from .manifest import DatasetManifest, PublishedManifest, PublishedSessionInput, SessionManifest


def _require_env(name: str) -> str:
    """Read and trim an upload setting from the environment, raising ValueError if missing or blank."""
    value = os.environ.get(name, "").strip()
    if not value:
        raise ValueError(f"{name} is not set")
    return value


def gcp_project() -> str:
    """GCP project that owns the datasets bucket (GCP_PROJECT)."""
    return _require_env("GCP_PROJECT")


def datasets_bucket() -> str:
    """Datasets bucket name (DATASETS_BUCKET)."""
    return _require_env("DATASETS_BUCKET")


def _published_gold_shas(bucket, prefix: str, session_ids) -> dict[str, str]:
    """Gold hash of each already-published session: the manifest's, else its gold blob's."""
    manifest_blob = bucket.blob(prefix + "manifest.json")
    if not manifest_blob.exists():
        return {}
    recorded = json.loads(manifest_blob.download_as_bytes()).get("gold_sha256") or {}
    shas = {sid: recorded[sid] for sid in session_ids if sid in recorded}
    for sid in session_ids:
        gold_blob = bucket.blob(f"{prefix}{sid}/{DATASET_GOLD}")
        if sid not in shas and gold_blob.exists():
            shas[sid] = canonical_sha256(json.loads(gold_blob.download_as_bytes()))
    return shas


def _session_input(
    engine: Engine, session: SessionManifest, transcript: Transcript, gold: Gold,
) -> PublishedSessionInput:
    """Check both tasks without calling a model and record the facts used by the catalog."""
    clinicians = {turn.speaker for turn in transcript.turns if turn.role == "clinician"}
    clients = {turn.speaker for turn in transcript.turns if turn.role == "client"}
    turn_ids = {turn.id for turn in transcript.turns}
    labels = gold.utterance_codes or []
    aligned_gold = gold.coded_span == session.coded_span and all(
        row.turn_id in turn_ids for row in labels
    )
    result = PublishedSessionInput(
        tasks=[],
        words=sum(len(turn.text.split()) for turn in transcript.turns),
        speakers=len({turn.speaker for turn in transcript.turns}),
        has_line_labels=aligned_gold and any(row.codes for row in labels),
    )
    if (
        not aligned_gold
        or len(clinicians) != 1 or not clients or clinicians & clients
        or any(turn.role is None for turn in transcript.turns)
        or len(session.change_goal) > MAX_CHANGE_GOAL_CHARS
        or len(transcript.turns) > TRANSCRIPT_MAX_TURNS
        or any(len(turn.text) > TRANSCRIPT_MAX_TURN_CHARS for turn in transcript.turns)
    ):
        return result
    try:
        engine.check_input(transcript, session.coded_span)
    except (InputError, InvalidCodedSpan, SessionTooLong):
        return result
    try:
        engine.check_input(
            transcript, session.coded_span,
            speaker_map={"subject": next(iter(clinicians))}, change_goal=session.change_goal,
        )
    except InputError:
        pass
    else:
        result.tasks.append(CODING_TASK)
    try:
        engine.detection_speakers(transcript.turns)
    except InputError:
        pass
    else:
        result.tasks.append(DETECTION_TASK)
    return result


def upload_dataset(
    manifest: DatasetManifest, cache: str | Path | None = None, *, client=None,
) -> int:
    """Preflight every session before writing; publish the listing manifest last.

    Only manifest-listed assets are uploaded, never arbitrary files from the cache.
    A supplied storage client is useful for callers with an existing ADC client.
    """
    cache_path = require_external_path(Path(cache) if cache is not None else default_cache())
    manifest = resolve_sessions(manifest, cache_path)
    dataset_path = cache_path / manifest.dataset_id
    prefix = f"datasets/{manifest.dataset_id}/"
    assets, gold_shas, session_inputs = [], {}, {}
    engine = Engine.load(DEFAULT_EVALUATION)
    for session in manifest.sessions:
        session_path = dataset_path / session.session_id
        gold_path = require_external_path(session_path / DATASET_GOLD)
        gold = load_gold(gold_path)
        gold_shas[session.session_id] = canonical_sha256(json.loads(gold_path.read_text()))
        if (gold.dataset_id, gold.session_id) != (manifest.dataset_id, session.session_id):
            raise ValueError(f"Gold identity mismatch: {session.session_id}")
        if gold.parse.warnings:
            raise ValueError(f"Unresolved conversion warnings: {session.session_id}; run convert first")
        for filename, content_type in (
            (DATASET_TRANSCRIPT, "application/json"), (DATASET_GOLD, "application/json"),
            *([("raw/coded.pdf", "application/pdf"), ("raw/uncoded.pdf", "application/pdf")]
              if manifest.source_format == "pdf" else []),
            *([(DATASET_AUDIO, "audio/mpeg")] if session.audio_url else []),
        ):
            path = (
                dataset_path / "raw" / session.session_id / Path(filename).name
                if filename.startswith("raw/") else session_path / filename
            )
            path = require_external_path(path)
            if not path.is_file():
                raise ValueError(f"Missing converted/reference asset: {path}; run fetch and convert first")
            assets.append((prefix + session.session_id + "/" + filename, path, content_type))
        transcript = Transcript.model_validate_json((session_path / DATASET_TRANSCRIPT).read_bytes())
        session_inputs[session.session_id] = _session_input(engine, session, transcript, gold)
    project, bucket_name = gcp_project(), datasets_bucket()
    if client is None:
        from google.cloud import storage

        client = storage.Client(project=project)
    bucket = client.bucket(bucket_name)
    changed = sorted(
        sid for sid, sha in _published_gold_shas(bucket, prefix, gold_shas).items()
        if gold_shas[sid] != sha)
    if changed:
        raise ValueError(
            f"Gold changed for published session id(s) {', '.join(changed)}; changed labels or transcript need a new session id (core rule 2)")

    def put(asset):
        name, path, content_type = asset
        bucket.blob(name).upload_from_filename(str(path), content_type=content_type)

    # Thousand-session datasets: upload objects concurrently; the listing manifest stays last.
    with ThreadPoolExecutor(max_workers=UPLOAD_WORKERS) as pool:
        list(pool.map(put, assets))
    mapping = load_mapping(manifest.dataset_id)
    published = PublishedManifest(
        **manifest.model_dump(), label_coverage=label_coverage(mapping),
        dataset_notes=mapping.dataset_notes, gold_sha256=gold_shas, session_inputs=session_inputs)
    bucket.blob(prefix + "manifest.json").upload_from_string(
        json.dumps(published.model_dump(mode="json"), indent=2) + "\n",
        content_type="application/json",
    )
    return len(assets) + 1
