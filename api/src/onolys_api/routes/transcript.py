"""Direct, owner-scoped transcript upload; only normalized v1 is persisted."""

import json
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from onolys_api.auth.deps import AuthUser, current_user
from onolys_api.errors import ApiError, ErrorResponse
from onolys_api.jobs.first_run import maybe_start_first_run
from onolys_api.pipeline.engine import validate_coded_input
from onolys_api.repo.base import NotFoundError
from onolys_api.routes.ids import ResourceId
from onolys_api.sessions.creation import CreateSessionResponse, SessionRef
from onolys_api.sessions.state import invalid_state, transition_plan
from onolys_api.transcription.transcript import (
    TranscriptInputError,
    inferred_clinician_speaker,
    parse_transcript_txt,
    store_transcript,
    validate_transcript_input,
)

MAX_TRANSCRIPT_BYTES = 1024 * 1024
router = APIRouter(
    prefix="/sessions/{id}",
    tags=["transcript"],
    responses={"default": {"model": ErrorResponse, "description": "Error"}},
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


def _persist(request: Request, uid: str, id: str, session, transcript, clinician) -> str:
    """The synchronous storage/Firestore sequence; runs in a worker thread."""
    repo = request.app.state.repo
    store_transcript(
        repo,
        request.app.state.blobs,
        uid,
        id,
        session,
        transcript,
        clinician,
        transition_plan=transition_plan,
    )
    maybe_start_first_run(
        repo,
        getattr(request.app.state, "queue", None),
        uid,
        id,
        request.app.state.settings,
        getattr(request.state, "request_id", None),
    )
    return repo.get_session(uid, id).state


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
    repo = request.app.state.repo
    # the repo and blob store are synchronous clients: every call runs off the event loop
    session = await run_in_threadpool(repo.get_session, user.uid, id)
    if session.state == "deleting":
        raise NotFoundError()
    if session.state != "created":
        raise invalid_state()
    if session.interview_id:
        # an interview session's transcript is its recording's: a typed one would be a free,
        # uncounted evaluation of arbitrary text
        raise invalid_state()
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
        if not raw.strip():
            raise TranscriptInputError(
                "empty_transcript",
                "The transcript must contain at least 50 words.",
                "turns",
                "required",
            )
        if media == "text/plain":
            transcript = parse_transcript_txt(bytes(raw))
        else:
            try:
                value = json.loads(raw)
            except (ValueError, UnicodeDecodeError, RecursionError):
                raise TranscriptInputError(
                    "transcript_invalid", "The transcript must be valid JSON.", "$", "invalid"
                ) from None
            transcript = validate_transcript_input(value)
        clinician = inferred_clinician_speaker(transcript)
    except TranscriptInputError as error:
        raise _public_error(error) from None

    validate_coded_input(transcript, session.coded_span)
    status = await run_in_threadpool(
        _persist, request, user.uid, id, session, transcript, clinician
    )
    return CreateSessionResponse(session=SessionRef(id=id, status=status))
