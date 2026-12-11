"""Session sources for a run: dataset manifest, saved upload, or pinned rerun."""

from onolys_api.external.gcs.blobs import BlobNotFoundError
from onolys_api.utils.error_codes import ErrorCode
from onolys_eval.constants import DATASET_GOLD, DATASET_TRANSCRIPT

from onolys_eval_backend.access import owned_upload
from onolys_eval_backend.catalog import dataset_gold_hashes, read_dataset
from onolys_eval_backend.constants import DATASETS_PREFIX
from onolys_eval_backend.errors import error
from onolys_eval_backend.eval_sessions import (
    EvalSession,
    SessionSource,
    read_transcript,
    session_fingerprint,
)
from onolys_eval_backend.runs.responses import SavedInputUnavailable


def dataset_sources(services, body):
    """Use manifest sessions in request order, with their saved coding spans and gold files."""
    ref = body.input
    manifest = read_dataset(services.datasets, ref.dataset_id)
    sessions = {s.session_id: s for s in manifest.sessions}
    if any(sid not in sessions for sid in ref.session_ids):
        raise ValueError("Unknown dataset session")
    gold_hashes = dataset_gold_hashes(services.datasets, manifest)
    sources = []
    for sid in ref.session_ids:
        session = sessions[sid]
        base = f"{DATASETS_PREFIX}{ref.dataset_id}/{sid}"
        sources.append(
            SessionSource(
                dataset_id=ref.dataset_id,
                dataset_session_id=sid,
                source="dataset",
                title=session.title,
                transcript_path=f"{base}/{DATASET_TRANSCRIPT}",
                gold_path=f"{base}/{DATASET_GOLD}" if sid in gold_hashes else None,
                gold_sha256=gold_hashes.get(sid),
                change_goal=session.change_goal,
                coded_span=session.coded_span.model_dump() if session.coded_span else None,
                language=body.language,
            )
        )
    return sources


def upload_sources(services, body, owner_uid):
    """Use an owned, ready upload and apply any request overrides to its saved settings."""
    ref = body.input
    upload = owned_upload(services.repository, ref.upload_id, owner_uid)
    if upload is None:
        error(
            ErrorCode.NOT_FOUND,
            detail="launch upload is absent or not owned by the caller",
        )
    if upload.get("status") != "ready":
        error(
            ErrorCode.INVALID_STATE,
            detail=f"upload {ref.upload_id} is {upload.get('status')}, not ready",
        )
    has_gold = upload.get("has_gold") is True and bool(upload.get("gold_path"))
    return [
        SessionSource(
            dataset_id=None,
            dataset_session_id=ref.upload_id,
            source="upload",
            title=upload.get("title") or ref.upload_id,
            transcript_path=upload["transcript_path"],
            gold_path=upload["gold_path"] if has_gold else None,
            change_goal=body.change_goal or upload.get("change_goal"),
            coded_span=body.coded_span.model_dump()
            if body.coded_span is not None
            else upload.get("coded_span"),
            language=body.language or upload.get("language"),
        ),
    ]


def saved_sessions(ref, pinned, sessions_by_id) -> list[EvalSession]:
    """Read the saved sessions in order and verify their pinned metadata."""
    gone = "A saved input session is no longer available. Create a new run."
    entries = sorted(pinned.items(), key=lambda item: item[1]["order"])
    expected = ref.session_ids if ref.dataset_id else [ref.upload_id]
    if [entry["dataset_session_id"] for _, entry in entries] != expected:
        raise SavedInputUnavailable(gone)

    changed = "A saved input transcript has changed. Create a new run."
    sessions = []
    for sid, entry in entries:
        session = sessions_by_id.get(sid)
        if session is None:
            raise SavedInputUnavailable(gone)
        if session.transcript_ref.sha256 != entry["transcript_sha256"]:
            raise SavedInputUnavailable(changed)
        fingerprint = session_fingerprint(session)
        if (
            session.sid != sid or session.sid != fingerprint[:32]
            or session.input_sha256 != fingerprint
            or session.dataset_session_id != entry["dataset_session_id"]
            or session.source != ("dataset" if ref.dataset_id else "upload")
            or session.dataset_id != ref.dataset_id
        ):
            raise SavedInputUnavailable("A saved input session has changed. Create a new run.")
        sessions.append(session)
    return sessions


def pinned_sessions(services, ref, pinned) -> list[EvalSession]:
    """Read the original sessions and verify their pinned transcript blobs."""
    sessions = saved_sessions(ref, pinned, services.repository.get_sessions(pinned))
    for session in sessions:
        try:
            read_transcript(services.blobs, session)
        except BlobNotFoundError:
            raise SavedInputUnavailable(
                "A saved input session is no longer available. Create a new run."
            ) from None
        except ValueError:
            raise SavedInputUnavailable(
                "A saved input transcript has changed. Create a new run."
            ) from None
    return sessions
