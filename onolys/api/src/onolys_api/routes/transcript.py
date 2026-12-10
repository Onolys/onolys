"""Transcript read route of a session."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from onolys_engine import Transcript

from onolys_api.auth.deps import AuthUser, current_user
from onolys_api.sessions import inputs
from onolys_api.utils.errors import ERROR_RESPONSES
from onolys_api.utils.ids import ResourceId

router = APIRouter(
    prefix="/sessions/{id}",
    tags=["transcript"],
    responses=ERROR_RESPONSES,
)
User = Annotated[AuthUser, Depends(current_user)]


class TranscriptView(Transcript):
    """The session's turns plus the clinician selection, when available."""
    clinician_speaker: str | None = None


@router.get(
    "/transcript",
    operation_id="getTranscript",
    response_model=TranscriptView,
    summary="The transcript, with roles once the clinician is detected",
    description=(
        "Owner-scoped; `Cache-Control: private, no-store`. Report offsets are code points into `turn.text`. 409 `invalid_state` before transcription finishes."  # noqa: E501
    ),
)
def get_transcript(
    id: ResourceId, request: Request, response: Response, user: User
) -> TranscriptView:
    """Read the session's turns, including the clinician assignment once detected."""
    transcript, clinician = inputs.read_transcript(request.app.state.db, user.uid, id)
    response.headers["Cache-Control"] = "private, no-store"
    return TranscriptView(**transcript.model_dump(), clinician_speaker=clinician)
