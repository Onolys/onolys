"""Asynchronous transcription task: one poll per delivery."""

import asyncio
import logging
from dataclasses import replace
from uuid import uuid4

from fastapi import APIRouter, Request
from onolys_api.external.stt.chain import SttEnqueueError, SttPollChain
from onolys_api.external.stt.types import AudioRef, SttCompletion, SttParams
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.transcript_input import (
    validate_transcript_input,
)
from onolys_eval.gold import Gold

from onolys_eval_backend.constants import (
    TRANSCRIBE_DEADLINE_S,
    UPLOADS_PREFIX,
)
from onolys_eval_backend.errors import error, failed_update, integer_label
from onolys_eval_backend.logs import emit
from onolys_eval_backend.uploads.common import (
    bundle,
    discard_candidate,
    read_json,
    utc_now,
    write_json,
)
from onolys_eval_backend.uploads.stt_state import stt_job, transition
from onolys_eval_backend.uploads.validation import (
    UPLOAD_SPAN,
    transcript_metadata,
    validate_gold,
    validate_span,
)

logger = logging.getLogger(__name__)
router = APIRouter()


async def _finish_transcription(services, uid, job, saved, complete: SttCompletion):
    """Validate the transcript and publish it only if the saved job state still matches."""
    transcript = validate_transcript_input(complete.transcript.model_dump(mode="json"))
    validate_span(transcript, UPLOAD_SPAN.validate_python(saved.get("coded_span")))
    if saved["has_gold"]:
        validate_gold(Gold.model_validate(await asyncio.to_thread(
            read_json, services.session_bucket, saved["gold_path"]
        )), transcript)
    metadata = transcript_metadata(transcript)
    await asyncio.to_thread(
        write_json,
        services.session_bucket,
        path := f"{UPLOADS_PREFIX}/{uid}/transcripts/{uuid4().hex}.json",
        transcript.model_dump(mode="json"),
    )
    changed = await transition(
        services, uid, job,
        {**metadata, "transcript_path": path, "stt_run": complete.run.model_dump(mode="json")},
    )
    if not changed:
        await discard_candidate(services.session_bucket, path)


async def dispatch_transcribe(services, body: dict):
    """Resume the persisted upload operation; each delivery performs at most one poll."""
    uid = body.get("upload_id") if isinstance(body, dict) else None
    n = body.get("n", 0) if isinstance(body, dict) else None
    if (not isinstance(uid, str) or not uid or not isinstance(n, int)
            or isinstance(n, bool) or n < 0):
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail=f"upload_id is {type(uid).__name__}, n is {integer_label(n)}; "
            "a non-empty upload_id and a poll number of at least 0 are required",
        )
    saved = await asyncio.to_thread(services.repository.get_upload, uid)
    if saved is None or saved["status"] != "transcribing":
        return {"status": "ok"}
    job = current = stt_job(saved)

    async def claim_start(stored, owner, until):
        nonlocal current
        claimed = await transition(
            services, uid, stored,
            {"stt_start_owner": owner, "stt_start_until": until.isoformat()},
        )
        if claimed:
            current = replace(stored, start_owner=owner, start_until=until)
        return claimed

    async def publish_handle(stored, handle):
        nonlocal current
        published = await transition(
            services, uid, stored, {"stt_handle": handle, "stt_start_until": None}
        )
        if published:
            current = replace(stored, handle=handle, start_until=None)
        return published

    async def enqueue(next_n, delay_s, name):
        await asyncio.to_thread(
            services.queue.enqueue, "transcribe", {"upload_id": uid, "n": next_n},
            delay_seconds=delay_s, task_id=f"upload-{uid}-{name}",
        )

    try:
        params = SttParams.model_validate(saved["stt_params"])
        adapter = services.stt_factory(params.provider)

        async def start():
            uri = services.blobs.uri(saved["input_path"])
            audio = AudioRef(uri=uri, mime=saved["content_type"])
            return await adapter.start(audio, params)

        chain = SttPollChain(
            adapter, budget_s=TRANSCRIBE_DEADLINE_S, claim_start=claim_start,
            publish_handle=publish_handle, enqueue=enqueue, now=utc_now,
        )
        delivery = await chain.deliver(job, n, start)
        if delivery.state == "expired":
            await transition(
                services, uid, current,
                failed_update(ErrorCode.DEADLINE_EXCEEDED, include_message=True),
            )
        elif delivery.state == "done":
            await _finish_transcription(services, uid, current, saved, delivery.completion)
    except SttEnqueueError:
        raise  # Delivery stays retryable; it must not become a provider failure.
    except Exception as exc:
        code = ErrorCode.TRANSCRIPTION_FAILED
        emit(logger, "transcribe_failed", logging.ERROR, exc=exc, upload_id=uid, error_code=code)
        await transition(services, uid, current, failed_update(code, include_message=True))
    return {"status": "ok"}


@router.post("/tasks/transcribe")
async def transcribe_task(request: Request):
    """Resume transcription for an upload, polling the provider at most once per delivery."""
    try:
        body = await request.json()
    except ValueError as exc:
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail="the task body is not JSON", exc=exc,
        )
    return await dispatch_transcribe(bundle(request), body)
