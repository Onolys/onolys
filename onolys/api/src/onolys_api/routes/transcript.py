"""Transcript upload and read routes of a session."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from onolys_engine import Transcript
from starlette.concurrency import run_in_threadpool

from onolys_api.auth.deps import AuthUser, current_user
from onolys_api.sessions import inputs
from onolys_api.sessions.creation import CreateSessionResponse, SessionRef
from onolys_api.sessions.inputs import persist_transcript, transcript_upload_session
from onolys_api.utils.constants import MAX_TRANSCRIPT_BYTES
from onolys_api.utils.errors import ERROR_RESPONSES, ApiError
from onolys_api.utils.ids import ResourceId
from onolys_api.utils.request_body import BodyTooLarge, read_bounded_body
from onolys_api.utils.transcript_input import TranscriptInputError, decode_transcript

router = APIRouter(
    prefix="/sessions/{id}",
    tags=["transcript"],
    responses=ERROR_RESPONSES,
)
User = Annotated[AuthUser, Depends(current_user)]


def _public_error(error: TranscriptInputError) -> ApiError:
    """Keep the input issue in the API response and use 413 for oversized input."""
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
    description=(
        "Created sessions only. Maximum 1 MiB. Needs at least two speakers (422 "
        "`speakers_not_separated`). A transcript without full roles has its clinician detected "
        "before anything is charged or stored: 503 `upstream_unavailable` (retry) or 502 "
        "`clinician_detection_failed` or `provider_credits_exhausted` cost nothing. May start the "
        "first run."
    ),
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
    """Provide transcript text or JSON directly to a newly created session."""
    db= request.app.state.db
    # the db and blob store are synchronous clients: every call runs off the event loop
    session = await run_in_threadpool(transcript_upload_session, db, user.uid, id)
    media = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media not in ("application/json", "text/plain"):
        raise ApiError.of(415, "unsupported_media_type", "Use application/json or text/plain.")

    # Keep the transcript-specific size error and validate the whole body before parsing.
    try:
        raw = await read_bounded_body(request, MAX_TRANSCRIPT_BYTES)
        transcript, clinician = decode_transcript(bytes(raw), media)
    except BodyTooLarge:
        raise _public_error(TranscriptInputError(
            "transcript_too_large", "The transcript may contain at most 1 MiB.", "$", "too_large"
        )) from None
    except TranscriptInputError as error:
        raise _public_error(error) from None

    status = await run_in_threadpool(
        persist_transcript, db, request.app.state.db.blobs,
        request.app.state.queue, request.app.state.settings,
        user.uid, id, session, transcript, clinician,
        getattr(request.state, "request_id", None),
    )
    return CreateSessionResponse(session=SessionRef(id=id, status=status))


class TranscriptView(Transcript):
    """The session's turns plus the clinician selection, when available."""
    clinician_speaker: str | None = None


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
    """Read the session's turns, including the clinician assignment if already confirmed."""
    transcript, clinician = inputs.read_transcript(request.app.state.db, user.uid, id)
    response.headers["Cache-Control"] = "private, no-store"
    return TranscriptView(**transcript.model_dump(), clinician_speaker=clinician)
