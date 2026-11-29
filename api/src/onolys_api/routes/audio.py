"""`/v1/sessions/{id}/audio`: signed upload, complete, signed read."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from onolys_api.audio import uploads
from onolys_api.auth.deps import AuthUser, current_user
from onolys_api.errors import ErrorResponse
from onolys_api.routes.ids import ResourceId
from onolys_api.sessions.creation import SessionRef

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
    uploads.complete_upload(
        request.app.state.db, request.app.state.db.blobs,
        getattr(request.app.state, "queue", None), user.uid, id,
        getattr(request.state, "request_id", None),
    )
    return {"session": SessionRef(id=id, status="validating")}


@router.get(
    "",
    operation_id="getAudio",
    response_model=AudioReadResponse,
    summary="Short-lived signed read URL for the original upload",
)
def get_audio(id: ResourceId, request: Request, user: User) -> AudioReadResponse:
    url, expires_at = uploads.get_audio(
        request.app.state.db, request.app.state.db.blobs, user.uid, id
    )
    return AudioReadResponse(url=url, expires_at=expires_at)
