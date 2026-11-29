"""Direct, owner-scoped transcript upload; only normalized v1 is persisted."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from onolys_api.auth.deps import AuthUser, current_user
from onolys_api.constants import MAX_TRANSCRIPT_BYTES
from onolys_api.errors import ApiError, ErrorResponse
from onolys_api.routes.ids import ResourceId
from onolys_api.sessions.creation import CreateSessionResponse, SessionRef
from onolys_api.sessions.inputs import persist_transcript, transcript_upload_session
from onolys_api.transcription.transcript import TranscriptInputError, decode_transcript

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
    session = await run_in_threadpool(transcript_upload_session, repo, user.uid, id)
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
        persist_transcript, repo, request.app.state.blobs,
        getattr(request.app.state, "queue", None), request.app.state.settings,
        user.uid, id, session, transcript, clinician,
        getattr(request.state, "request_id", None),
    )
    return CreateSessionResponse(session=SessionRef(id=id, status=status))
