"""`GET /v1/upload-limits`: the limits the validator enforces, for web pre-checks."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from onolys_api.audio.rules import upload_limits
from onolys_api.auth.deps import AuthUser, current_user
from onolys_api.errors import ErrorResponse

ERRORS = {"default": {"model": ErrorResponse, "description": "Error"}}
router = APIRouter(prefix="/upload-limits", tags=["upload"], responses=ERRORS)
User = Annotated[AuthUser, Depends(current_user)]


class UploadLimits(BaseModel):
    max_bytes: int
    max_duration_s: float
    interview_max_duration_s: float
    short_warning_s: float
    extensions: list[str]
    mime_types: list[str]


@router.get(
    "", operation_id="getUploadLimits", response_model=UploadLimits, summary="Upload limits"
)
def get_upload_limits(request: Request, user: User) -> UploadLimits:
    return UploadLimits(**upload_limits(request.app.state.settings, request.app.state.presets))
