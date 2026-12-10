"""Signed-URL recording upload: start, then complete."""

import asyncio
import json
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Request
from onolys_api.utils.audio_formats import media_types, sniff
from onolys_api.utils.constants import ACCEPTED_FORMATS, MAX_UPLOAD_BYTES
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.errors import allowed_value_label
from onolys_engine import MAX_CHANGE_GOAL_CHARS
from onolys_eval.gold import Gold
from pydantic import ValidationError

from onolys_eval_backend.constants import (
    MAX_GOLD_BYTES,
    MAX_UPLOAD_LANGUAGE_CHARS,
    SIGNED_URL_TTL_S,
    UPLOADS_PREFIX,
)
from onolys_eval_backend.errors import ErrorResponse, error, failed_update, integer_label
from onolys_eval_backend.uploads.common import (
    AudioUploadResponse,
    UploadResponse,
    bundle,
    read_upload,
    response,
    utc_now,
    write_json,
)
from onolys_eval_backend.uploads.stt_state import ensure_audio_dispatch
from onolys_eval_backend.uploads.validation import UPLOAD_SPAN, validate_gold

router = APIRouter()
# FastAPI also registers the span components through the typed run request.
_span_schema = UPLOAD_SPAN.json_schema(ref_template="#/components/schemas/{model}")
_span_schema.pop("$defs", None)
_AUDIO_FIELDS = {
    "filename": {"type": "string"},
    "content_type": {"type": "string"},
    "size": {"type": "integer", "minimum": 1, "maximum": MAX_UPLOAD_BYTES},
    "change_goal": {"type": "string", "maxLength": MAX_CHANGE_GOAL_CHARS},
    "language": {"type": "string", "minLength": 1, "maxLength": MAX_UPLOAD_LANGUAGE_CHARS},
    "coded_span": _span_schema,
    "gold": {"description": "Gold label JSON. The service validates its contents."},
}


@router.post(
    "/v1/uploads/audio",
    response_model=AudioUploadResponse,
    responses={ErrorCode.BODY_TOO_LARGE.http_status: {"model": ErrorResponse}},
    openapi_extra={"requestBody": {"required": True, "content": {"application/json": {
        "schema": {
            "type": "object",
            "required": ["filename", "size"],
            "properties": _AUDIO_FIELDS,
            "additionalProperties": False,
        },
    }}}},
)
async def start_audio_upload(request: Request):
    """Direct-to-bucket recording upload: avoids Cloud Run's 32 MiB request cap and RAM use.

    JSON body: filename, content_type, size, optional change_goal, language, coded_span, gold.
    Returns a signed PUT target; the client then calls POST /v1/uploads/{id}/complete.
    """
    try:
        body = await request.json()
    except ValueError as exc:
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail="the body is not JSON", exc=exc,
        )
    if not isinstance(body, dict) or set(body) - _AUDIO_FIELDS.keys():
        unknown = len(set(body) - _AUDIO_FIELDS.keys()) if isinstance(body, dict) else 0
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail=f"the body is {type(body).__name__} with {unknown} unknown fields; "
            "expected an object with only the documented fields",
        )
    ext = Path(str(body.get("filename") or "")).suffix.lower()
    media = str(body.get("content_type") or "").split(";", 1)[0].strip().lower()
    format_key = ext.removeprefix(".")
    types = media_types(format_key)
    if not types or (media and media not in types):
        error(
            ErrorCode.UNSUPPORTED_MEDIA_TYPE,
            detail=f"extension {allowed_value_label(format_key, ACCEPTED_FORMATS)} "
            f"with media type {allowed_value_label(media, types)}; allowed types {sorted(types)}",
        )
    size = body.get("size")
    if not isinstance(size, int) or isinstance(size, bool) or size < 1:
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail=f"size is {integer_label(size)}; a positive integer is required",
        )
    if size > MAX_UPLOAD_BYTES:
        error(
            ErrorCode.BODY_TOO_LARGE,
            detail=f"recording size {size} exceeds limit {MAX_UPLOAD_BYTES}",
        )
    change_goal, language = body.get("change_goal", ""), body.get("language", "en")
    if (
        not isinstance(change_goal, str)
        or not isinstance(language, str)
        or len(change_goal) > MAX_CHANGE_GOAL_CHARS
        or not 1 <= len(language) <= MAX_UPLOAD_LANGUAGE_CHARS
    ):
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail=f"change_goal is {type(change_goal).__name__} "
            f"(max {MAX_CHANGE_GOAL_CHARS} chars), language is {type(language).__name__} "
            f"(1 to {MAX_UPLOAD_LANGUAGE_CHARS} chars)",
        )
    try:
        span = UPLOAD_SPAN.validate_python(body.get("coded_span"))
        gold = None
        if body.get("gold") is not None:
            gold_size = len(json.dumps(body["gold"]))
            if gold_size > MAX_GOLD_BYTES:
                error(
                    ErrorCode.BODY_TOO_LARGE,
                    detail=f"gold size {gold_size} exceeds limit {MAX_GOLD_BYTES}",
                )
            gold = Gold.model_validate(body["gold"])
            validate_gold(gold, None)  # turn IDs are checked once the transcript exists
    except (ValidationError, ValueError, TypeError, RecursionError) as exc:
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail="gold or coded span rejected", exc=exc,
        )
    services = bundle(request)
    params = services.stt_params(language)
    uid = uuid4().hex
    prefix = f"{UPLOADS_PREFIX}/{uid}"
    content_type = media or sorted(types)[0]
    saved = {
        "name": Path(str(body["filename"])).name,
        "kind": "audio",
        "input_path": f"{prefix}/input{ext}",
        "transcript_path": f"{prefix}/transcript.json",
        "gold_path": f"{prefix}/gold.json" if gold else None,
        "has_gold": gold is not None,
        "change_goal": change_goal,
        "language": language,
        "coded_span": span.model_dump() if span is not None else None,
        "content_type": content_type,
        "expected_size": size,
        "created_by": request.state.user_email,
        "owner_uid": request.state.user_uid,
        "created_at": utc_now().isoformat(),
        "status": "awaiting_upload",
        "speakers": [],
        "clinician_speaker": None,
        "stt_params": params.model_dump(mode="json"),
    }
    target = await asyncio.to_thread(
        services.session_bucket.signed_upload,
        saved["input_path"],
        content_type,
        max_bytes=MAX_UPLOAD_BYTES,
        expires_in=SIGNED_URL_TTL_S,
        min_bytes=1,
        create_only=True,
    )
    if gold:
        await asyncio.to_thread(
            write_json,
            services.session_bucket,
            saved["gold_path"],
            gold.model_dump(mode="json", by_alias=True),
        )
    await asyncio.to_thread(services.repository.create_upload, uid, saved)
    return {
        **response(uid, saved),
        "upload": {"url": target.url, "method": target.method, "headers": target.headers},
    }


@router.post("/v1/uploads/{upload_id}/complete", response_model=UploadResponse)
async def complete_audio_upload(upload_id: str, request: Request):
    """After uploading the recording, call this to verify the file and start transcription."""
    saved = await read_upload(request, upload_id)
    if saved["status"] != "awaiting_upload":
        # Idempotent: a repeated call after success reports the current state.
        if saved["status"] in {"transcribing", "awaiting_speakers", "ready"}:
            if saved["status"] == "transcribing":
                await ensure_audio_dispatch(bundle(request), upload_id, saved)
            return response(upload_id, saved)
        error(
            ErrorCode.INVALID_STATE,
            detail=f"upload {upload_id} is {saved['status']}; only awaiting_upload can be "
            "completed",
        )
    services = bundle(request)
    size = await asyncio.to_thread(services.session_bucket.size, saved["input_path"])
    if size is None:
        error(
            ErrorCode.INVALID_STATE,
            detail=f"upload {upload_id} has no recording in storage yet "
            f"(expected {saved.get('expected_size')} bytes)",
        )
    ext = Path(saved["input_path"]).suffix
    head = b""
    if 0 < size <= MAX_UPLOAD_BYTES:
        head = await asyncio.to_thread(
            services.session_bucket.read_range, saved["input_path"], 0, 16,
        )
    if not 0 < size <= MAX_UPLOAD_BYTES or sniff(head) != ext.removeprefix("."):
        failed = failed_update(ErrorCode.UNSUPPORTED_AUDIO, include_message=True)
        changed = await asyncio.to_thread(
            services.repository.transition_upload, upload_id, "awaiting_upload", failed
        )
        if not changed:
            return response(upload_id, await read_upload(request, upload_id))
        error(
            ErrorCode.UNSUPPORTED_AUDIO,
            detail=f"upload {upload_id}: {size} bytes (limit {MAX_UPLOAD_BYTES}) sniffed as "
            f"{sniff(head)!r}, but the extension is {ext!r}",
        )
    updates = {"status": "transcribing", "transcribing_since": utc_now().isoformat()}
    transitioned = await asyncio.to_thread(
        services.repository.transition_upload, upload_id, "awaiting_upload", updates
    )
    if not transitioned:
        current = await read_upload(request, upload_id)
        if current["status"] == "transcribing":
            await ensure_audio_dispatch(services, upload_id, current)
        return response(upload_id, current)
    await ensure_audio_dispatch(services, upload_id, saved)
    return response(upload_id, {**saved, **updates})
