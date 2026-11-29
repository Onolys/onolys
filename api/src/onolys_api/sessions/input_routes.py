"""Transcript upload and speaker selection routes of a session."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from onolys_engine import Transcript
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from onolys_api.auth.deps import AuthUser, current_user
from onolys_api.constants import MAX_TRANSCRIPT_BYTES
from onolys_api.data.models import SessionState
from onolys_api.errors import ERROR_RESPONSES, ApiError
from onolys_api.ids import ResourceId
from onolys_api.sessions import inputs
from onolys_api.sessions.creation import CreateSessionResponse, SessionRef
from onolys_api.sessions.inputs import persist_transcript, transcript_upload_session
from onolys_api.transcription.transcript import TranscriptInputError, decode_transcript

router = APIRouter(
    prefix="/sessions/{id}",
    tags=["transcript"],
    responses=ERROR_RESPONSES,
)
User = Annotated[AuthUser, Depends(current_user)]


def _public_error(error: TranscriptInputError) -> ApiError:
    return ApiError(
        413 if error.code == "transcript_too_large" else 422,
        error.message,
        [
            {
                "code": error.code,
                "message": error.message,
                "field": error.field,
                "issue": error.issue,
            }
        ],
    )


@router.put(
    "/transcript",
    operation_id="uploadTranscript",
    status_code=202,
    response_model=CreateSessionResponse,
    summary="Upload a transcript.v1 JSON or label-prefixed UTF-8 text file",
    description="Created sessions only. Maximum 1 MiB. May start the first run.",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {"schema": {"type": "object"}},
                "text/plain": {"schema": {"type": "string"}},
            },
        }
    },
)
async def upload_transcript(
    id: ResourceId,
    request: Request,
    user: User,
) -> CreateSessionResponse:
    db= request.app.state.db
    # the db and blob store are synchronous clients: every call runs off the event loop
    session = await run_in_threadpool(transcript_upload_session, db, user.uid, id)
    media = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media not in ("application/json", "text/plain"):
        raise ApiError.of(415, "unsupported_media_type", "Use application/json or text/plain.")

    # This route owns its body limit so an oversized stream can never be parsed and stored
    # as a valid prefix by the generic middleware. Check before appending each chunk.
    raw = bytearray()
    try:
        length = request.headers.get("content-length", "")
        if length.isdigit() and int(length) > MAX_TRANSCRIPT_BYTES:
            raise TranscriptInputError(
                "transcript_too_large",
                "The transcript may contain at most 1 MiB.",
                "$",
                "too_large",
            )
        async for chunk in request.stream():
            if len(raw) + len(chunk) > MAX_TRANSCRIPT_BYTES:
                raise TranscriptInputError(
                    "transcript_too_large",
                    "The transcript may contain at most 1 MiB.",
                    "$",
                    "too_large",
                )
            raw.extend(chunk)
        transcript, clinician = decode_transcript(bytes(raw), media)
    except TranscriptInputError as error:
        raise _public_error(error) from None

    status = await run_in_threadpool(
        persist_transcript, db, request.app.state.db.blobs,
        getattr(request.app.state, "queue", None), request.app.state.settings,
        user.uid, id, session, transcript, clinician,
        getattr(request.state, "request_id", None),
    )
    return CreateSessionResponse(session=SessionRef(id=id, status=status))


speakers_router = APIRouter(prefix="/sessions/{id}", tags=["speakers"], responses=ERROR_RESPONSES)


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


@speakers_router.get(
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
    speakers, clinician = inputs.get_speakers(request.app.state.db, user.uid, id)
    return SpeakersView(speakers=speakers, clinician_speaker=clinician)


@speakers_router.post(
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
        request.app.state.db, getattr(request.app.state, "queue", None),
        request.app.state.settings, user.uid, id, body.clinician_speaker,
        getattr(request.state, "request_id", None),
    )
    return ConfirmResponse(
        session=ConfirmSessionRef(id=id, status=status), clinician_speaker=body.clinician_speaker
    )


@speakers_router.get(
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
    transcript, clinician = inputs.read_transcript(request.app.state.db, user.uid, id)
    response.headers["Cache-Control"] = "private, no-store"
    return TranscriptView(**transcript.model_dump(), clinician_speaker=clinician)
