"""Upload validation: transcript and gold checks, bounded multipart."""

from onolys_api.utils.request_body import BodyTooLarge, bounded_stream
from onolys_api.utils.transcript_input import inferred_clinician_speaker
from onolys_engine import CodedSpan, Engine
from onolys_eval.constants import DEFAULT_EVALUATION
from pydantic import TypeAdapter
from starlette.formparsers import MultiPartException, MultiPartParser

from onolys_eval_backend.constants import (
    MAX_BODY_BYTES,
)
from onolys_eval_backend.uploads.common import error

UPLOAD_SPAN = TypeAdapter(CodedSpan | None)
SAMPLES_PER_SPEAKER = 3


def _speaker_samples(transcript):
    """Group turns by speaker in first-seen order: label and the first full-text samples."""
    out: dict[str, dict] = {}
    for turn in transcript.turns:
        info = out.setdefault(turn.speaker, {"speaker": turn.speaker, "samples": []})
        if len(info["samples"]) < SAMPLES_PER_SPEAKER:
            info["samples"].append(turn.text)
    return list(out.values())


def transcript_metadata(transcript):
    """Collect speaker samples and mark the upload ready if the clinician can be inferred."""
    clinician = inferred_clinician_speaker(transcript)
    return {
        "status": "ready" if clinician else "awaiting_speakers",
        "clinician_speaker": clinician,
        "speakers": _speaker_samples(transcript),
    }


def validate_span(transcript, span: CodedSpan | None):
    """Check that the selected transcript span fits the default evaluation's input limits."""
    Engine.load(DEFAULT_EVALUATION).check_input(transcript, span)


def validate_gold(gold, transcript):
    """With a transcript available, check that the reference span and turn IDs fit it."""
    if transcript is None:
        return
    validate_span(transcript, gold.coded_span)
    ids = {turn.id for turn in transcript.turns}
    if any(row.turn_id not in ids for row in gold.utterance_codes or []):
        error(422, "gold_invalid", "Gold refers to an unknown transcript turn.")


async def bounded_form(request):
    """Parse the upload form within the body, file count, and field count limits."""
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
