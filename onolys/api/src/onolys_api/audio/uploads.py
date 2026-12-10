"""Signed recording uploads, staged validation and original recording reads."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from onolys_api.audio.rules import ACCEPTED_EXTENSIONS, ACCEPTED_MIME_TYPES, resolve_format
from onolys_api.external.cloud_tasks.queue import TaskPayload, TaskQueue
from onolys_api.external.firestore.store import Db, NotFoundError
from onolys_api.external.gcs.blobs import BlobNotFoundError, BlobStore, SignedUpload
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions import lifecycle as sessions_lifecycle
from onolys_api.sessions.lifecycle import owned_open
from onolys_api.sessions.models import SessionDoc
from onolys_api.sessions.state import invalid_state, transition_plan
from onolys_api.usage.limits import LimitDefaults
from onolys_api.utils import paths
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import (
    CANONICAL_TYPES,
    INTERVIEW_ENDED,
    INTERVIEW_UPLOADED,
    MAX_UPLOAD_BYTES,
    READ_URL_TTL_S,
    SESSION_UPLOAD_INCOMPLETE,
    SESSION_UPLOADING,
    SESSION_VALIDATING,
)
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.errors import ApiError, allowed_value_label
from onolys_api.utils.paths import original_key, staging_key
from onolys_api.voice import service as voice_service


def request_upload(
    db: Db, blobs: BlobStore, uid: str, id: str, content_type: str,
    filename_ext: str, size_bytes: int,
) -> tuple[SignedUpload, str]:
    """Reserve a staging key, replace any earlier upload and sign a size-limited PUT."""
    fmt = resolve_format(content_type, filename_ext)
    if fmt is None:
        ext = filename_ext.strip().lstrip(".").lower()
        media = content_type.split(";", 1)[0].strip().lower()
        raise ApiError(
            ErrorCode.UNSUPPORTED_AUDIO,
            detail=f"unsupported file type {allowed_value_label(ext, ACCEPTED_EXTENSIONS)}, content type {allowed_value_label(media, ACCEPTED_MIME_TYPES)}",  # noqa: E501
        )
    if size_bytes > MAX_UPLOAD_BYTES:
        raise ApiError(
            ErrorCode.AUDIO_TOO_LARGE,
            detail=f"recording size {size_bytes} exceeds limit {MAX_UPLOAD_BYTES}",
        )
    owned_open(db, uid, id)
    upload_id = uuid4().hex
    canonical = CANONICAL_TYPES[fmt]
    # Commit the state change and reservation together so completion can check the same upload ID.
    previous = sessions_lifecycle.transition_session(db,
        uid, id,
        transition_plan(
            to=SESSION_UPLOADING,
            extra_fields={
                "upload": {
                    "upload_id": upload_id,
                    "format": fmt,
                    "content_type": canonical,
                    "size_bytes": size_bytes,
                }
            },
        ),
    )  # fmt: skip
    # A later reservation can already have staged its recording by the time cleanup runs.
    if previous is not None and previous.upload is not None:
        blobs.delete(staging_key(uid, id, previous.upload.upload_id))
    signed = blobs.signed_upload(staging_key(uid, id, upload_id), canonical, MAX_UPLOAD_BYTES)
    return signed, upload_id


def complete_upload(
    db: Db, blobs: BlobStore, queue: TaskQueue, uid: str, id: str,
    request_id: str | None = None, *, settings: Settings,
) -> None:
    """Verify the staged object and queue validation, allowing a repeat after a queue error."""
    try:
        session = owned_open(db, uid, id)
    except NotFoundError:
        # a signed PUT that landed after a DELETE staged a blob nothing else would sweep
        # (the bucket lifecycle rule is the backstop); `uid` scopes this to the caller
        blobs.delete_prefix(paths.upload_prefix(uid, id))
        raise
    if (
        session.state not in (SESSION_UPLOADING, SESSION_UPLOAD_INCOMPLETE, SESSION_VALIDATING)
        or session.upload is None
    ):
        raise invalid_state()
    if not blobs.exists(staging_key(uid, id, session.upload.upload_id)):
        raise ApiError(
            ErrorCode.INVALID_STATE,
            detail=f"no staged audio for upload {session.upload.upload_id} of session {id}",
        )
    def require_final_goal(current: SessionDoc) -> None:
        if not current.has_final_change_goal:
            raise ApiError(
                ErrorCode.CHANGE_GOAL_REQUIRED, detail=f"no final change goal for session {id}"
            )

    if session.state in (SESSION_UPLOADING, SESSION_UPLOAD_INCOMPLETE):
        checked = session.upload.upload_id

        def ready_to_submit(current: SessionDoc) -> None:
            if current.upload is None or current.upload.upload_id != checked:
                raise invalid_state()  # a new upload replaced the one we checked
            require_final_goal(current)

        sessions_lifecycle.transition_session(db,
            uid, id,
            transition_plan(to=SESSION_VALIDATING, step="validate", guard=ready_to_submit),
            charge=LimitDefaults.from_settings(settings),
        )
    else:
        require_final_goal(session)
    try:
        queue.enqueue(
            TaskPayload(
                kind="validate",
                uid=uid,
                sid=id,
                request_id=request_id,
            )
        )  # name-deduplicated: a repeated `complete` is harmless
    except Exception:
        # state stays `validating`, so the client can simply call `complete` again
        raise ApiError(ErrorCode.UPSTREAM_UNAVAILABLE) from None
    if (
        session.interview_id
    ):  # the interview's audio is in: `ended` -> `uploaded` (once, idempotent)
        voice_service.transition_interview(
            db, uid, session.interview_id, (INTERVIEW_ENDED,), INTERVIEW_UPLOADED,
        )


def get_audio(db: Db, blobs: BlobStore, uid: str, id: str) -> tuple[str, datetime]:
    """Sign a short-lived link to the original recording and give its expiry time."""
    owned_open(db, uid, id)
    recording = next((r for r in sessions_docs.list_recordings(db, uid, id) if r.format), None)
    if recording is None or recording.format not in CANONICAL_TYPES:
        raise NotFoundError()
    key = original_key(uid, id, recording.format)
    if not blobs.exists(key):
        raise NotFoundError()
    try:
        url = blobs.signed_read_url(key, READ_URL_TTL_S)
    except BlobNotFoundError:
        raise NotFoundError() from None
    return url, datetime.now(UTC) + timedelta(seconds=READ_URL_TTL_S)
