"""Transcript upload validation, language handling and atomic storage."""

import json
import re
from collections.abc import Callable
from uuid import uuid4

from onolys_engine import Transcript
from pydantic import ValidationError

from onolys_api.constants import (
    SAMPLES_PER_SPEAKER,
    SESSION_AWAITING_INPUT,
    TRANSCRIPT_ID,
    TRANSCRIPTS_COLLECTION,
)
from onolys_api.constants import TRANSCRIPT_MAX_SPEAKERS as MAX_SPEAKERS
from onolys_api.constants import TRANSCRIPT_MAX_TURN_CHARS as MAX_TURN_CHARS
from onolys_api.constants import TRANSCRIPT_MAX_TURNS as MAX_TURNS
from onolys_api.constants import TRANSCRIPT_MIN_WORDS as MIN_WORDS
from onolys_api.data import blobs as large
from onolys_api.data import paths
from onolys_api.data.models import SessionDoc, TranscriptDoc


class TranscriptInputError(ValueError):
    """Transport-independent upload error, with no transcript content in its details."""

    def __init__(self, code: str, message: str, field: str, issue: str):
        super().__init__(message)
        self.code = code
        self.message = message
        self.field = field
        self.issue = issue


def _invalid(field: str, issue: str, message: str) -> TranscriptInputError:
    return TranscriptInputError("transcript_invalid", message, field, issue)


def _schema_error(error: ValidationError) -> TranscriptInputError:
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
    return _invalid(field, issue, "The transcript does not match transcript.v1.")


def validate_transcript_input(value: object) -> Transcript:
    """Validate uploaded v1 data and enforce limits for either upload format.

    Body byte limits belong to the HTTP layer, before decoding. Coded-span duration
    and word caps belong to the engine after span selection, not to upload validation.
    """
    try:
        transcript = Transcript.model_validate(value)
    except ValidationError as error:
        raise _schema_error(error) from None

    if len(transcript.turns) > MAX_TURNS:
        raise _invalid("turns", "too_large", "The transcript may contain at most 5,000 turns.")
    speakers = set()
    words = 0
    for index, turn in enumerate(transcript.turns):
        if len(turn.text) > MAX_TURN_CHARS:
            raise _invalid(
                f"turns/{index}/text", "too_long", "A turn may contain at most 20,000 characters."
            )
        speakers.add(turn.speaker)
        words += len(turn.text.split())
    if len(speakers) > MAX_SPEAKERS:
        raise _invalid("turns", "too_large", "The transcript may contain at most 8 speakers.")
    if words < MIN_WORDS:
        raise TranscriptInputError(
            "empty_transcript",
            "The transcript must contain at least 50 words.",
            "turns",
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
            "empty_transcript", "The transcript must contain at least 50 words.",
            "turns", "required",
        )
    if media == "text/plain":
        transcript = parse_transcript_txt(raw)
    else:
        try:
            value = json.loads(raw)
        except (ValueError, UnicodeDecodeError, RecursionError):
            raise TranscriptInputError(
                "transcript_invalid", "The transcript must be valid JSON.", "$", "invalid"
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
            "turns", "invalid", "The transcript may identify only one clinician speaker."
        )
    if any(turn.role == "client" and turn.speaker in clinicians for turn in transcript.turns):
        raise _invalid("turns", "invalid", "A speaker cannot be both clinician and client.")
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
                "transcript_invalid", "The transcript must be UTF-8 text.", "$", "invalid"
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
                "transcript_invalid",
                "The transcript must begin with a speaker label followed by a colon.",
                "$",
                "invalid",
            )
    return validate_transcript_input({"turns": turns})


_BCP47 = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8}){0,3}$")


PRIMARY_LANGUAGES = frozenset(
    "aa ab ae af ak am an ar as av ay az ba be bg bh bi bm bn bo br bs ca ce ch co cr cs cu cv cy "
    "da de dv dz ee el en eo es et eu fa ff fi fj fo fr fy ga gd gl gn gu gv ha he hi ho hr ht hu "
    "hy hz ia id ie ig ii ik io is it iu ja jv ka kg ki kj kk kl km kn ko kr ks ku kv kw ky la lb "
    "lg li ln lo lt lu lv mg mh mi mk ml mn mr ms mt my na nb nd ne ng nl nn no nr nv ny oc oj om "
    "or os pa pi pl ps pt qu rm rn ro ru rw sa sc sd se sg si sk sl sm sn so sq sr ss st su sv sw "
    "ta te tg th ti tk tl tn to tr ts tt tw ty ug uk ur uz ve vi vo wa wo xh yi yo za zh zu "
    "fil yue".split()
)


def is_supported_language(tag: str) -> bool:
    return tag == "auto" or (
        bool(_BCP47.match(tag)) and tag.split("-", 1)[0].lower() in PRIMARY_LANGUAGES
    )


def session_language(session_language: str, transcript_language: str | None) -> str:
    """Prefer the selected language, then the transcript language, then `auto`."""
    if session_language not in ("", "auto"):
        return session_language
    return transcript_language or "auto"


def store_transcript(
    db, blobs, uid: str, sid: str, session: SessionDoc, transcript: Transcript,
    clinician: str | None, *, transition_plan: Callable, transition_session: Callable,
) -> None:  # fmt: skip
    """Synchronous storage/Firestore sequence; call from a worker thread when on the event loop."""
    # ONE transaction: the `created` check, the transcript doc and the move to
    # `awaiting_input` commit together, so two concurrent PUTs cannot both write.
    pointer = large.pack(
        blobs,
        paths.transcript_upload_key(uid, sid, uuid4().hex),
        transcript.model_dump(mode="json"),
    )  # a unique key: the losing PUT must not overwrite the winner's blob
    language = session_language(session.language, transcript.language)
    tdoc = TranscriptDoc.build(transcript, pointer, language)
    try:
        transition_session(db,
            uid, sid,
            transition_plan(
                to=SESSION_AWAITING_INPUT, step=None, only_from=("created",),
                flags={"transcript_ready": True, "speaker_confirmed": clinician is not None},
                extra_fields={
                    "clinician_speaker": clinician, "stt": None,
                    "language": language,
                },
            ),
            children=((
                paths.relative_child(TRANSCRIPTS_COLLECTION, TRANSCRIPT_ID), tdoc.to_store(), False,
            ),),
        )  # fmt: skip
    except Exception:
        if pointer is not None:
            blobs.delete(pointer.key)
        raise
