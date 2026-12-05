"""`/v1/sessions/{id}/audio` (signed upload, complete, signed read) and `GET /v1/upload-limits`."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from onolys_engine import MITI_MAX_CODED_MINUTES, MITI_MAX_CODED_WORDS
from pydantic import BaseModel, ConfigDict, Field

from onolys_api.audio import uploads
from onolys_api.audio.rules import upload_limits
from onolys_api.auth.deps import AuthUser, current_user
from onolys_api.sessions.creation import SessionRef
from onolys_api.utils.constants import (
    MAX_TRANSCRIPT_BYTES,
    SESSION_TITLE_MAX_CHARS,
    SESSION_VALIDATING,
    TRANSCRIPT_MIN_WORDS,
)
from onolys_api.utils.errors import ERROR_RESPONSES
from onolys_api.utils.ids import ResourceId

router = APIRouter(prefix="/sessions/{id}/audio", tags=["audio"], responses=ERROR_RESPONSES)
User = Annotated[AuthUser, Depends(current_user)]


class AudioUploadRequest(BaseModel):
    """The browser's file details, used to choose a supported format and sign a PUT."""
    model_config = ConfigDict(extra="forbid")

    content_type: str = Field("", max_length=100, description="Browser type; may be empty")
    size_bytes: int = Field(ge=1, description="File size; above 300 MB is `audio_too_large`")
    filename_ext: str = Field("", max_length=16, description="Used only when content_type is empty")


class AudioUploadResponse(BaseModel):
    """A signed PUT and the headers the client must send to stage the recording."""
    upload_url: str
    upload_id: str
    required_headers: dict[str, str] = Field(
        description="Send exactly these headers with the PUT (the canonical Content-Type)"
    )


class AudioReadResponse(BaseModel):
    """Temporary access to the original recording, with the time that access expires."""
    url: str
    expires_at: datetime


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
    """Request a signed PUT and the exact headers to send when uploading the recording."""
    signed, upload_id = uploads.request_upload(
        request.app.state.db, request.app.state.db.blobs, user.uid, id,
        body.content_type, body.filename_ext, body.size_bytes,
    )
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
    """Notify the service that the signed PUT succeeded so validation can begin."""
    uploads.complete_upload(
        request.app.state.db, request.app.state.db.blobs,
        request.app.state.queue, user.uid, id,
        getattr(request.state, "request_id", None),
        settings=request.app.state.settings,
    )
    return {"session": SessionRef(id=id, status=SESSION_VALIDATING)}


@router.get(
    "",
    operation_id="getAudio",
    response_model=AudioReadResponse,
    summary="Short-lived signed read URL for the original upload",
)
def get_audio(id: ResourceId, request: Request, user: User) -> AudioReadResponse:
    """Get a signed download URL for the original recording, along with its expiry time."""
    url, expires_at = uploads.get_audio(
        request.app.state.db, request.app.state.db.blobs, user.uid, id
    )
    return AudioReadResponse(url=url, expires_at=expires_at)


limits_router = APIRouter(prefix="/upload-limits", tags=["upload"], responses=ERROR_RESPONSES)


class UploadLimits(BaseModel):
    """Accepted recording formats and size, duration, transcript and coding limits."""
    max_bytes: int
    max_duration_s: float
    interview_max_duration_s: float
    short_warning_s: float
    extensions: list[str]
    mime_types: list[str]
    transcript_max_bytes: int
    transcript_min_words: int
    session_title_max_chars: int
    coded_max_duration_s: int = Field(description="Longest coded portion, seconds")
    coded_max_words: int = Field(description="Most words in a coded portion")


@limits_router.get(
    "", operation_id="getUploadLimits", response_model=UploadLimits, summary="Upload limits"
)
def get_upload_limits(request: Request, user: User) -> UploadLimits:
    """Check accepted formats and limits before uploading audio or a transcript."""
    return UploadLimits(
        **upload_limits(request.app.state.settings, request.app.state.presets),
        transcript_max_bytes=MAX_TRANSCRIPT_BYTES,
        transcript_min_words=TRANSCRIPT_MIN_WORDS,
        session_title_max_chars=SESSION_TITLE_MAX_CHARS,
        coded_max_duration_s=MITI_MAX_CODED_MINUTES * 60,
        coded_max_words=MITI_MAX_CODED_WORDS,
    )
