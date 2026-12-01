"""Upload validation: transcript and gold checks, bounded multipart."""

from onolys_api.request_body import BodyTooLarge, bounded_stream
from onolys_api.transcription.transcript import (
    inferred_clinician_speaker,
    speaker_samples,
)
from onolys_engine import CodedSpan, Engine
from onolys_eval.constants import DEFAULT_EVALUATION
from onolys_eval.contracts import CodedSpan as UploadCodedSpan
from pydantic import TypeAdapter
from starlette.formparsers import MultiPartException, MultiPartParser

from onolys_eval_backend.constants import (
    MAX_BODY_BYTES,
)
from onolys_eval_backend.uploads.common import error

UPLOAD_SPAN = TypeAdapter(UploadCodedSpan)


def transcript_metadata(transcript):
    clinician = inferred_clinician_speaker(transcript)
    return {
        "status": "ready" if clinician else "awaiting_speakers",
        "clinician_speaker": clinician,
        "speakers": [
            {"speaker": s["speaker"], "samples": s["samples"]}
            for s in speaker_samples(transcript, skip_unknown=False, max_chars=None)
        ],
    }


def validate_span(transcript, span):
    Engine.load(DEFAULT_EVALUATION).check_input(
        transcript, CodedSpan.model_validate(span) if span is not None else None
    )


def validate_gold(gold, transcript):
    if transcript is None:
        return
    validate_span(transcript, gold.coded_span.model_dump() if gold.coded_span else None)
    ids = {turn.id for turn in transcript.turns}
    if any(row.turn_id not in ids for row in gold.utterance_codes or []):
        error(422, "gold_invalid", "Gold refers to an unknown transcript turn.")


async def bounded_form(request):
    if not request.headers.get("content-type", "").lower().startswith("multipart/form-data;"):
        error(415, "unsupported_media_type", "Use multipart/form-data.")
    class MultipartTooLarge(MultiPartException):
        pass

    async def multipart_stream():
        try:
            async for chunk in bounded_stream(request, MAX_BODY_BYTES):
                yield chunk
        except BodyTooLarge:
            # The parser closes its spooled files when this exception is raised.
            raise MultipartTooLarge("Upload exceeds the size limit.") from None

    try:
        return await MultiPartParser(
            request.headers, multipart_stream(), max_files=2, max_fields=3
        ).parse()
    except MultipartTooLarge:
        error(413, "upload_too_large", "Upload exceeds the size limit.")
    except MultiPartException:
        error(400, "multipart_invalid", "Invalid multipart upload.")
