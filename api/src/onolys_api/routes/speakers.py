"""`/v1/sessions/{id}/speakers`, `.../speakers/confirm`, `.../transcript`.

The speaker gate is the last human input. `confirm` selects the clinician once in
`awaiting_input` (every other speaker counts as client). Identical retries do not write and
still call the first-run gate, including after a run starts. Different selections conflict;
failed and cancelled sessions refuse confirmation, and deleting sessions remain hidden.
The transcript read is owner-scoped and `private, no-store`: it carries PHI.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from onolys_engine import Transcript
from pydantic import BaseModel, ConfigDict, Field

from onolys_api.auth.deps import AuthUser, current_user
from onolys_api.data.models import SessionState
from onolys_api.errors import ErrorResponse
from onolys_api.routes.ids import ResourceId
from onolys_api.sessions import inputs

ERRORS = {"default": {"model": ErrorResponse, "description": "Error"}}
router = APIRouter(prefix="/sessions/{id}", tags=["speakers"], responses=ERRORS)
User = Annotated[AuthUser, Depends(current_user)]


class SpeakerInfo(BaseModel):
    speaker: str
    turn_count: int
    samples: list[str] = Field(description="Up to 3 of the speaker's first lines")


class SpeakersView(BaseModel):
    speakers: list[SpeakerInfo]
    clinician_speaker: str | None = None


class ConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clinician_speaker: str = Field(min_length=1, max_length=200)


class ConfirmSessionRef(BaseModel):
    id: str
    status: SessionState


class ConfirmResponse(BaseModel):
    session: ConfirmSessionRef
    clinician_speaker: str


class TranscriptView(Transcript):
    clinician_speaker: str | None = None


@router.get(
    "/speakers",
    operation_id="getSpeakers",
    response_model=SpeakersView,
    summary="Speakers with sample lines, for picking the clinician",
    description=(
        "Every speaker in first-appearance order, each with up to 3 sample lines. 409 "
        "`invalid_state` until the transcript is ready."
    ),
)
def get_speakers(id: ResourceId, request: Request, user: User) -> SpeakersView:
    speakers, clinician = inputs.get_speakers(request.app.state.repo, user.uid, id)
    return SpeakersView(speakers=speakers, clinician_speaker=clinician)


@router.post(
    "/speakers/confirm",
    operation_id="confirmSpeakers",
    status_code=202,
    response_model=ConfirmResponse,
    summary="Pick the clinician speaker (every other speaker is the client)",
    description=(
        "First selection is allowed in `awaiting_input` once the transcript is ready. "
        "An identical confirmed selection returns 202 without writing and may start the first "
        "run, including after a run starts. A different selection or a failed/cancelled session "
        "is 409 `invalid_state`; deleting sessions are 404."
    ),
)
def confirm_speakers(
    id: ResourceId, body: ConfirmRequest, request: Request, user: User
) -> ConfirmResponse:
    status = inputs.confirm_speakers(
        request.app.state.repo, getattr(request.app.state, "queue", None),
        request.app.state.settings, user.uid, id, body.clinician_speaker,
        getattr(request.state, "request_id", None),
    )
    return ConfirmResponse(
        session=ConfirmSessionRef(id=id, status=status), clinician_speaker=body.clinician_speaker
    )


@router.get(
    "/transcript",
    operation_id="getTranscript",
    response_model=TranscriptView,
    summary="The transcript, with roles once the clinician is confirmed",
    description=(
        "Owner-scoped; `Cache-Control: private, no-store`. Report offsets are code points into "
        "`turn.text`. 409 `invalid_state` before transcription finishes."
    ),
)
def get_transcript(
    id: ResourceId, request: Request, response: Response, user: User
) -> TranscriptView:
    transcript, clinician = inputs.read_transcript(request.app.state.repo, user.uid, id)
    response.headers["Cache-Control"] = "private, no-store"
    return TranscriptView(**transcript.model_dump(), clinician_speaker=clinician)
