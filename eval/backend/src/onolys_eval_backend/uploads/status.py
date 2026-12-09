"""Upload status polling and clinician speaker choice."""

import asyncio
from uuid import uuid4

from fastapi import APIRouter, Request
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.transcript_input import (
    validate_transcript_input,
)

from onolys_eval_backend.constants import (
    TRANSCRIBE_DEADLINE_S,
    UPLOADS_PREFIX,
)
from onolys_eval_backend.errors import error
from onolys_eval_backend.uploads.common import (
    UploadResponse,
    bundle,
    discard_candidate,
    failed_update,
    read_json,
    read_upload,
    response,
    utc_now,
    write_json,
)
from onolys_eval_backend.uploads.stt_state import stt_job, transition
from onolys_eval_backend.uploads.validation import transcript_metadata

router = APIRouter()
_SPEAKER_FIELD = "clinician_speaker"


@router.get("/v1/uploads/{upload_id}", response_model=UploadResponse)
async def get_upload(upload_id: str, request: Request):
    """Check upload progress, available speakers, and any transcription failure."""
    saved = await read_upload(request, upload_id)
    if saved["status"] == "transcribing" and (
        utc_now() - stt_job(saved).queued_at
    ).total_seconds() > TRANSCRIBE_DEADLINE_S:
        # Reconcile a chain whose last poll was lost: the budget, not a task, ends it.
        timeout = failed_update(ErrorCode.DEADLINE_EXCEEDED)
        changed = await transition(bundle(request), upload_id, stt_job(saved), timeout)
        saved = ({**saved, **timeout} if changed
                 else await read_upload(request, upload_id))
    return response(upload_id, saved)


@router.post(
    "/v1/uploads/{upload_id}/speakers",
    response_model=UploadResponse,
    openapi_extra={"requestBody": {"required": True, "content": {"application/json": {
        "schema": {"type": "object", "required": [_SPEAKER_FIELD],
                   "properties": {_SPEAKER_FIELD: {"type": "string"}}},
    }}}},
)
async def pick_speaker(upload_id: str, request: Request):
    """Choose an observed speaker as the clinician so the transcript is ready for evaluation."""
    saved = await read_upload(request, upload_id)
    if saved["status"] not in {"ready", "awaiting_speakers"}:
        error(
            ErrorCode.INVALID_STATE,
            detail=f"upload {upload_id} is {saved['status']}; speakers can be chosen once it is "
            "ready or awaiting_speakers",
        )
    try:
        body = await request.json()
    except ValueError as exc:
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail=f"upload {upload_id}: the body is not JSON ({type(exc).__name__})", exc=exc,
        )
    speaker = body.get(_SPEAKER_FIELD) if isinstance(body, dict) else None
    observed = {row["speaker"] for row in saved["speakers"]}
    if not isinstance(speaker, str) or speaker not in observed:
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail=f"upload {upload_id}: {_SPEAKER_FIELD} is "
            f"{'an unobserved label' if isinstance(speaker, str) else type(speaker).__name__}; "
            f"{len(observed)} speakers were observed",
        )
    services = bundle(request)
    transcript = validate_transcript_input(
        await asyncio.to_thread(read_json, services.session_bucket, saved["transcript_path"])
    )
    transcript = transcript.model_copy(
        update={
            "turns": [
                turn.model_copy(
                    update={"role": "clinician" if turn.speaker == speaker else "client"}
                )
                for turn in transcript.turns
            ]
        }
    )
    metadata = transcript_metadata(transcript)
    await asyncio.to_thread(
        write_json,
        services.session_bucket,
        path := f"{UPLOADS_PREFIX}/{upload_id}/transcripts/{uuid4().hex}.json",
        transcript.model_dump(mode="json"),
    )
    metadata["transcript_path"] = path
    changed = await asyncio.to_thread(
        services.repository.transition_upload, upload_id, saved["status"], metadata,
        match={"transcript_path": saved["transcript_path"],
               "clinician_speaker": saved.get("clinician_speaker")},
    )
    if changed:
        return response(upload_id, {**saved, **metadata})
    await discard_candidate(services.session_bucket, path)
    current = await read_upload(request, upload_id)
    if current["status"] == "ready" and current.get("clinician_speaker") == speaker:
        return response(upload_id, current)
    error(
        ErrorCode.CONFLICT,
        detail=f"upload {upload_id} changed while choosing the speaker "
        f"(now {current['status']})",
    )
