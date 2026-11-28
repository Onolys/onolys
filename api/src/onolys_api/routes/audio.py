"""`/v1/sessions/{id}/audio`: signed upload, complete, signed read."""

from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from onolys_api.audio.rules import CANONICAL_TYPES, MAX_UPLOAD_BYTES, resolve_format
from onolys_api.auth.deps import AuthUser, current_user
from onolys_api.data import paths
from onolys_api.data.paths import original_key, staging_key
from onolys_api.errors import ApiError, ErrorResponse
from onolys_api.repo.base import NotFoundError
from onolys_api.routes.ids import ResourceId
from onolys_api.sessions.creation import SessionRef
from onolys_api.sessions.state import invalid_state, transition_plan
from onolys_api.storage.base import READ_URL_TTL_S, BlobNotFoundError
from onolys_api.tasks.queue import TaskPayload

ERRORS = {"default": {"model": ErrorResponse, "description": "Error"}}
router = APIRouter(prefix="/sessions/{id}/audio", tags=["audio"], responses=ERRORS)
User = Annotated[AuthUser, Depends(current_user)]


class AudioUploadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content_type: str = Field("", max_length=100, description="Browser type; may be empty")
    size_bytes: int = Field(ge=1, description="File size; above 300 MB is `audio_too_large`")
    filename_ext: str = Field("", max_length=16, description="Used only when content_type is empty")


class AudioUploadResponse(BaseModel):
    upload_url: str
    upload_id: str
    required_headers: dict[str, str] = Field(
        description="Send exactly these headers with the PUT (the canonical Content-Type)"
    )


class AudioReadResponse(BaseModel):
    url: str
    expires_at: datetime


def _owned_open(request: Request, user: AuthUser, id: str):
    s = request.app.state.repo.get_session(user.uid, id)
    if s.state == "deleting":
        raise NotFoundError()
    return s


@router.post(
    "",
    operation_id="requestAudioUpload",
    response_model=AudioUploadResponse,
    summary="Get a signed PUT URL for the recording",
    description=(
        "Maps browser aliases (`audio/x-m4a`, `audio/mp4`, `audio/mpeg`, empty type + "
        "`filename_ext`) to one canonical type, returns one signed PUT (15 min) pinned to it and "
        "to a 300 MB size range; the client sends exactly `required_headers`. Unknown type is "
        "422 `unsupported_audio`, over 300 MB is 422 `audio_too_large`. "
        "State becomes `uploading` (also resumes an `upload_incomplete` session)."
    ),
)
def request_upload(
    id: ResourceId, body: AudioUploadRequest, request: Request, user: User
) -> AudioUploadResponse:
    fmt = resolve_format(body.content_type, body.filename_ext)
    if fmt is None:
        raise ApiError.of(422, "unsupported_audio", "The audio type is not supported.")
    if body.size_bytes > MAX_UPLOAD_BYTES:
        raise ApiError.of(422, "audio_too_large", "The audio file is larger than 300 MB.")
    repo, blobs = request.app.state.repo, request.app.state.blobs
    _owned_open(request, user, id)
    upload_id = uuid4().hex
    canonical = CANONICAL_TYPES[fmt]
    # ONE transaction: the move to `uploading` and the new `upload` commit together, so a
    # concurrent `complete` either validated the old upload first (this is then a 409) or sees the
    # new one and refuses. 409 invalid_state unless created|uploading|upload_incomplete.
    repo.transition_session(
        user.uid, id,
        transition_plan(
            to="uploading",
            extra_fields={
                "upload": {
                    "upload_id": upload_id,
                    "format": fmt,
                    "content_type": canonical,
                    "size_bytes": body.size_bytes,
                }
            },
        ),
    )  # fmt: skip
    # a fresh URL replaces every earlier one: also sweeps strays a stale signed URL wrote
    blobs.delete_prefix(paths.upload_prefix(user.uid, id))
    signed = blobs.signed_upload(staging_key(user.uid, id, upload_id), canonical, MAX_UPLOAD_BYTES)
    return AudioUploadResponse(
        upload_url=signed.url, upload_id=upload_id, required_headers=signed.headers
    )


@router.post(
    "/complete",
    operation_id="completeAudioUpload",
    status_code=202,
    response_model=dict[str, SessionRef],
    summary="Tell the server the PUT finished",
    description="Returns 202 and enqueues `validate`; transcription starts after it passes.",
)
def complete_upload(id: ResourceId, request: Request, user: User) -> dict[str, SessionRef]:
    repo, blobs = request.app.state.repo, request.app.state.blobs
    try:
        session = _owned_open(request, user, id)
    except NotFoundError:
        # a signed PUT that landed after a DELETE staged a blob nothing else would sweep
        # (the bucket lifecycle rule is the backstop); `user.uid` scopes this to the caller
        blobs.delete_prefix(paths.upload_prefix(user.uid, id))
        raise
    if (
        session.state not in ("uploading", "upload_incomplete", "validating")
        or session.upload is None
    ):
        raise invalid_state()
    if not blobs.exists(staging_key(user.uid, id, session.upload.upload_id)):
        raise ApiError.of(409, "invalid_state", "No uploaded audio was found for this session.")
    queue = getattr(request.app.state, "queue", None)
    if queue is None:
        raise ApiError.of(503, "upstream_unavailable", "Service temporarily unavailable.")
    if session.state in ("uploading", "upload_incomplete"):
        checked = session.upload.upload_id

        def still_that_upload(current) -> None:
            if current.upload is None or current.upload.upload_id != checked:
                raise invalid_state()  # a new upload replaced the one we checked

        repo.transition_session(
            user.uid, id,
            transition_plan(to="validating", step="validate", guard=still_that_upload),
        )
    try:
        queue.enqueue(
            TaskPayload(
                kind="validate",
                uid=user.uid,
                sid=id,
                request_id=getattr(request.state, "request_id", None),
            )
        )  # name-deduplicated: a repeated `complete` is harmless
    except Exception:
        # state stays `validating`, so the client can simply call `complete` again
        raise ApiError.of(503, "upstream_unavailable", "Service temporarily unavailable.") from None
    if (
        session.interview_id
    ):  # the interview's audio is in: `ended` -> `uploaded` (once, idempotent)
        repo.transition_interview(user.uid, session.interview_id, ("ended",), "uploaded")
    return {"session": SessionRef(id=id, status="validating")}


@router.get(
    "",
    operation_id="getAudio",
    response_model=AudioReadResponse,
    summary="Short-lived signed read URL for the original upload",
)
def get_audio(id: ResourceId, request: Request, user: User) -> AudioReadResponse:
    repo, blobs = request.app.state.repo, request.app.state.blobs
    _owned_open(request, user, id)
    recording = next((r for r in repo.list_recordings(user.uid, id) if r.format), None)
    if recording is None or recording.format not in CANONICAL_TYPES:
        raise NotFoundError()
    key = original_key(user.uid, id, recording.format)
    if not blobs.exists(key):
        raise NotFoundError()
    try:
        url = blobs.signed_read_url(key, READ_URL_TTL_S)
    except BlobNotFoundError:
        raise NotFoundError() from None
    return AudioReadResponse(
        url=url, expires_at=datetime.now(UTC) + timedelta(seconds=READ_URL_TTL_S)
    )
