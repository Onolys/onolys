"""Transcript upload validation, parsing and language handling."""

import json
import re

from onolys_engine import TRANSCRIPT_MAX_TURN_CHARS, TRANSCRIPT_MAX_TURNS, Transcript
from pydantic import ValidationError

from onolys_api.utils.constants import (
    PRIMARY_TRANSCRIPT_LANGUAGES,
    SAMPLES_PER_SPEAKER,
    TRANSCRIPT_LANGUAGE_RE,
    TRANSCRIPT_MAX_SPEAKERS,
    TRANSCRIPT_MIN_WORDS,
)
from onolys_api.utils.error_codes import ErrorCode


class TranscriptInputError(ValueError):
    """Transport-independent upload error. `issue` is the public reason; `detail` is a message
    built with the real counts and limits (never transcript text), for logs only."""

    def __init__(self, code: ErrorCode, detail: str, issue: str):
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.issue = issue


def _invalid(issue: str, detail: str) -> TranscriptInputError:
    """The standard invalid-transcript error code with an issue and a constructed detail."""
    return TranscriptInputError(ErrorCode.TRANSCRIPT_INVALID, detail, issue)


def _schema_error(error: ValidationError) -> TranscriptInputError:
    """Map the first validation issue to a field and reason without revealing user text."""
    first = error.errors(include_input=False, include_context=False)[0]
    kind = first["type"]
    # An extra key is arbitrary user text. Report its known parent rather than echoing it.
    location = first["loc"][:-1] if kind == "extra_forbidden" else first["loc"]
    field = "/".join(str(part) for part in location) or "$"
    if kind in ("missing", "string_too_short", "string_pattern_mismatch"):
        issue = "required"
    elif kind == "extra_forbidden":
        issue = "unknown_key"
    elif kind.endswith("_type"):
        issue = "invalid_type"
    else:
        issue = "invalid"
    return _invalid(issue, f"transcript does not match transcript.v1: {kind} at {field}")


def validate_transcript_input(value: object) -> Transcript:
    """Validate uploaded v1 data and enforce limits for either upload format.

    Body byte limits belong to the HTTP layer, before decoding. Coded-span duration
    and word caps belong to the engine after span selection, not to upload validation.
    """
    try:
        transcript = Transcript.model_validate(value)
    except ValidationError as error:
        raise _schema_error(error) from None

    if len(transcript.turns) > TRANSCRIPT_MAX_TURNS:
        raise _invalid(
            "too_large",
            f"transcript has {len(transcript.turns)} turns, limit {TRANSCRIPT_MAX_TURNS}",
        )
    speakers = set()
    words = 0
    for index, turn in enumerate(transcript.turns):
        if len(turn.text) > TRANSCRIPT_MAX_TURN_CHARS:
            raise _invalid(
                "too_long",
                f"turn {index} has {len(turn.text)} characters, limit {TRANSCRIPT_MAX_TURN_CHARS}",
            )
        speakers.add(turn.speaker)
        words += len(turn.text.split())
    if len(speakers) > TRANSCRIPT_MAX_SPEAKERS:
        raise _invalid(
            "too_large",
            f"transcript has {len(speakers)} speakers, limit {TRANSCRIPT_MAX_SPEAKERS}",
        )
    if words < TRANSCRIPT_MIN_WORDS:
        raise TranscriptInputError(
            ErrorCode.EMPTY_TRANSCRIPT,
            f"transcript has {words} words, minimum {TRANSCRIPT_MIN_WORDS}",
            "required",
        )
    if "language" not in transcript.model_fields_set:
        # Preserve an omitted upload language even though the model defaults to English.
        return transcript.model_copy(update={"language": None})
    return transcript


def decode_transcript(raw: bytes, media: str) -> tuple[Transcript, str | None]:
    """Parse one bounded JSON or text upload and infer fully supplied clinician roles."""
    if not raw.strip():
        raise TranscriptInputError(
            ErrorCode.EMPTY_TRANSCRIPT,
            f"body of {len(raw)} bytes has no text, minimum {TRANSCRIPT_MIN_WORDS} words",
            "required",
        )
    if media == "text/plain":
        transcript = parse_transcript_txt(raw)
    else:
        try:
            value = json.loads(raw)
        except (ValueError, UnicodeDecodeError, RecursionError):
            raise TranscriptInputError(
                ErrorCode.TRANSCRIPT_INVALID, f"transcript body of {len(raw)} bytes is not JSON",
                "invalid",
            ) from None
        transcript = validate_transcript_input(value)
    return transcript, inferred_clinician_speaker(transcript)


def speaker_samples(
    transcript: Transcript,
    *,
    skip_unknown: bool,
    max_chars: int | None,
    per_speaker: int = SAMPLES_PER_SPEAKER,
) -> list[dict]:
    """Group turns by speaker in first-seen order: label, turn count and the first samples.

    Callers choose whether unknown speakers are skipped and whether snippets are truncated.
    """
    out: dict[str, dict] = {}
    for turn in transcript.turns:
        if skip_unknown and turn.speaker == "unknown":
            continue
        info = out.setdefault(turn.speaker, dict(speaker=turn.speaker, turn_count=0, samples=[]))
        info["turn_count"] += 1
        if len(info["samples"]) < per_speaker:
            info["samples"].append(turn.text if max_chars is None else turn.text[:max_chars])
    return list(out.values())


def inferred_clinician_speaker(transcript: Transcript) -> str | None:
    """Reject incompatible explicit roles and leave partial roles for confirmation."""
    clinicians = {turn.speaker for turn in transcript.turns if turn.role == "clinician"}
    if len(clinicians) > 1:
        raise _invalid(
            "invalid", f"transcript names {len(clinicians)} clinician speakers, at most 1 allowed"
        )
    both = sum(turn.role == "client" and turn.speaker in clinicians for turn in transcript.turns)
    if both:
        raise _invalid("invalid", f"{both} client turns belong to the clinician speaker")
    if not clinicians or any(turn.role is None for turn in transcript.turns):
        return None
    return next(iter(clinicians))


_LABEL = re.compile(r"^([^:\r\n]{1,40}):[ \t]*(.*)$")


_ROLES = {"T": "clinician", "C": "client"}


_KNOWN = {
    "T",
    "C",
    "TH",
    "CL",
    "THERAPIST",
    "CLIENT",
    "CLINICIAN",
    "COUNSELOR",
    "COUNSELLOR",
    "INTERVIEWER",
    "INTERVIEWEE",
    "PATIENT",
    "PARTICIPANT",
    "SPEAKER",
    "DOCTOR",
    "DR",
    "PROVIDER",
    "PT",
}


_TIMESTAMP = re.compile(
    r"^\s*\[?\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?\]?[ \t]+(?=[^:\r\n]{1,40}:)"
)


_NAME = re.compile(r"^[^\W\d_][\w.'-]*(?: [\w.'-]+){0,3}$")


def _candidate(line: str) -> tuple[str, str] | None:
    """Return (label, text) when the line has a plausible label shape, else None."""
    line = _TIMESTAMP.sub("", line, count=1)
    match = _LABEL.fullmatch(line)
    if not match:
        return None
    label = match.group(1).strip()
    if not label or not _NAME.fullmatch(label):
        return None
    return label, match.group(2)


def parse_transcript_txt(source: str | bytes) -> Transcript:
    """Label lines start turns; all other nonblank lines continue the last turn."""
    if isinstance(source, bytes):
        try:
            source = source.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise TranscriptInputError(
                ErrorCode.TRANSCRIPT_INVALID, f"transcript of {len(source)} bytes is not UTF-8",
                "invalid",
            ) from None
    source = source.removeprefix("\ufeff").replace("\r\n", "\n")
    turns: list[dict] = []
    lines = [line for line in source.split("\n") if line.strip()]
    candidates = [_candidate(line) for line in lines]
    counts: dict[str, int] = {}
    for found in candidates:
        if found:
            key = found[0].casefold()
            counts[key] = counts.get(key, 0) + 1
    sole = len(counts) == 1
    # With no role-style or repeated label to anchor on (e.g. "Pat: ...\nSam: ..."), a name that
    # appears once is still a speaker if it is one of the first two labels in the file; any later
    # one-off "word:" line stays a continuation. Labels are used as written, never invented.
    anchored = any(k.upper() in _KNOWN or n >= 2 for k, n in counts.items())
    opening = set(list(counts)[:2])

    def accepted(found: tuple[str, str] | None) -> bool:
        if not found:
            return False
        label = found[0]
        if label.upper() in _KNOWN or counts[label.casefold()] >= 2 or sole:
            return True
        return not anchored and label.casefold() in opening

    for line, found in zip(lines, candidates, strict=True):
        if accepted(found):
            label, rest = found
            canonical = label.upper()
            speaker = canonical if canonical in _ROLES else label
            turns.append(
                {
                    "id": f"t{len(turns) + 1}",
                    "speaker": speaker,
                    "role": _ROLES.get(canonical),
                    "text": rest.strip(),
                }
            )
        elif turns:
            turns[-1]["text"] += "\n" + line.strip()
        else:
            raise TranscriptInputError(
                ErrorCode.TRANSCRIPT_INVALID,
                f"transcript of {len(lines)} lines does not begin with a speaker label",
                "invalid",
            )
    return validate_transcript_input({"turns": turns})


def is_supported_language(tag: str) -> bool:
    """Accept automatic detection or a well-formed tag with an allowed primary language."""
    return tag == "auto" or (
        bool(TRANSCRIPT_LANGUAGE_RE.match(tag))
        and tag.split("-", 1)[0].lower() in PRIMARY_TRANSCRIPT_LANGUAGES
    )


def session_language(session_language: str, transcript_language: str | None) -> str:
    """Prefer the selected language, then the transcript language, then `auto`."""
    if session_language not in ("", "auto"):
        return session_language
    return transcript_language or "auto"
