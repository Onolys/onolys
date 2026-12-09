"""Multipart upload of a transcript and optional gold labels."""

import asyncio
import json
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Request
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.errors import allowed_value_label
from onolys_api.utils.transcript_input import (
    TranscriptInputError,
    parse_transcript_txt,
    validate_transcript_input,
)
from onolys_engine import MAX_CHANGE_GOAL_CHARS, InvalidCodedSpan, SessionTooLong
from onolys_eval.gold import Gold
from pydantic import ValidationError
from starlette.datastructures import UploadFile

from onolys_eval_backend.constants import (
    MAX_GOLD_BYTES,
    MAX_TRANSCRIPT_BYTES,
    MAX_UPLOAD_LANGUAGE_CHARS,
    UPLOADS_PREFIX,
)
from onolys_eval_backend.errors import error
from onolys_eval_backend.uploads.common import (
    UploadResponse,
    bundle,
    response,
    utc_now,
    write_json,
)
from onolys_eval_backend.uploads.validation import (
    UPLOAD_SPAN,
    bounded_form,
    transcript_metadata,
    validate_gold,
    validate_span,
)

router = APIRouter()
_FORM_FIELDS = {
    "file": {"type": "string", "format": "binary"},
    "gold": {"type": "string", "format": "binary"},
    "change_goal": {"type": "string", "maxLength": MAX_CHANGE_GOAL_CHARS},
    "language": {"type": "string", "minLength": 1, "maxLength": MAX_UPLOAD_LANGUAGE_CHARS},
    "coded_span": {"type": "string", "description": "JSON encoded coded span."},
}


@router.post(
    "/v1/uploads",
    response_model=UploadResponse,
    openapi_extra={"requestBody": {"required": True, "content": {"multipart/form-data": {
        "schema": {
            "type": "object",
            "required": ["file"],
            "properties": _FORM_FIELDS,
            "additionalProperties": False,
        }
    }}}},
)
async def upload(request: Request):
    """Submit a JSON or plain-text transcript with optional reference labels and a coded span."""
    form = await bounded_form(request)
    try:
        if len(form) != len(form.multi_items()) or set(form) - _FORM_FIELDS.keys():
            unknown = len(set(form) - _FORM_FIELDS.keys())
            error(
                ErrorCode.INVALID_PARAMETERS,
                detail=f"{unknown} unknown form fields; {len(form.multi_items())} values for "
                f"{len(form)} fields (each field may appear once)",
            )
        file, gold_file = form.get("file"), form.get("gold")
        if not isinstance(file, UploadFile) or (
            gold_file is not None and not isinstance(gold_file, UploadFile)
        ):
            error(
                ErrorCode.INVALID_PARAMETERS,
                detail=f"file is {type(file).__name__}, gold is {type(gold_file).__name__}; "
                "both must be uploaded files, and file is required",
            )
        ext = Path(file.filename or "").suffix.lower()
        media = (file.content_type or "").split(";", 1)[0].strip().lower()
        allowed = {".json": "application/json", ".txt": "text/plain"}
        if ext not in allowed or (media and media != allowed[ext]):
            error(
                ErrorCode.UNSUPPORTED_MEDIA_TYPE,
                detail=f"extension {allowed_value_label(ext, allowed)} "
                f"with media type {allowed_value_label(media, allowed.values())}; "
                f"allowed {sorted(allowed.items())}",
            )
        raw = await file.read(MAX_TRANSCRIPT_BYTES + 1)
        if len(raw) > MAX_TRANSCRIPT_BYTES:
            error(
                ErrorCode.TRANSCRIPT_TOO_LARGE,
                detail=f"input file exceeds {MAX_TRANSCRIPT_BYTES} bytes",
            )
        if not raw:
            error(ErrorCode.EMPTY_TRANSCRIPT, detail="the input file has 0 bytes")
        change_goal, language = form.get("change_goal", ""), form.get("language", "auto")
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
        span_value = form.get("coded_span")
        span = UPLOAD_SPAN.validate_python(json.loads(span_value) if span_value else None)
        transcript = (
            parse_transcript_txt(raw)
            if ext == ".txt"
            else validate_transcript_input(json.loads(raw))
        )
        validate_span(transcript, span)
        gold = None
        if gold_file is not None:
            gold_raw = await gold_file.read(MAX_GOLD_BYTES + 1)
            if len(gold_raw) > MAX_GOLD_BYTES:
                error(
                    ErrorCode.BODY_TOO_LARGE, detail=f"gold file exceeds {MAX_GOLD_BYTES} bytes"
                )
            gold = Gold.model_validate_json(gold_raw)
            validate_gold(gold, transcript)
        services = bundle(request)
        uid = uuid4().hex
        prefix = f"{UPLOADS_PREFIX}/{uid}"
        saved = {
            "name": Path(file.filename or "input").name,
            "kind": "transcript",
            "input_path": f"{prefix}/input{ext}",
            "transcript_path": f"{prefix}/transcript.json",
            "gold_path": f"{prefix}/gold.json" if gold else None,
            "has_gold": gold is not None,
            "change_goal": change_goal,
            "language": language,
            "coded_span": span.model_dump() if span is not None else None,
            "content_type": allowed[ext],
            "created_by": request.state.user_email,
            "owner_uid": request.state.user_uid,
            "created_at": utc_now().isoformat(),
            **transcript_metadata(transcript),
        }
        # Blocking client calls run off the event loop so other requests keep flowing.
        await asyncio.to_thread(
            services.session_bucket.put_bytes, saved["input_path"], raw,
            content_type=saved["content_type"]
        )
        if gold:
            await asyncio.to_thread(
                write_json,
                services.session_bucket,
                saved["gold_path"],
                gold.model_dump(mode="json", by_alias=True),
            )
        await asyncio.to_thread(
            write_json,
            services.session_bucket,
            saved["transcript_path"],
            transcript.model_dump(mode="json"),
        )
        await asyncio.to_thread(services.repository.create_upload, uid, saved)
        return response(uid, saved)
    except TranscriptInputError as exc:
        error(exc.code, detail=exc.detail, exc=exc)
    except (
        InvalidCodedSpan,
        SessionTooLong,
        ValidationError,
        ValueError,
        UnicodeDecodeError,
        RecursionError,
        TypeError,
    ) as exc:
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail="transcript, gold or coded span rejected", exc=exc,
        )
    finally:
        await form.close()
