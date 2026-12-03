"""Segment the selected turns into volleys: uninterrupted subject speech, with the facilitative
input of others kept inside it (manual pp.13, 15-16)."""

import re
import unicodedata
from dataclasses import dataclass, field

import pysbd

from onolys_engine.implementation.core.runner import step
from onolys_engine.implementation.core.state import Part, RoleTurn, State, Volley
from onolys_engine.implementation.core.transcript_v1 import TranscriptTurn
from onolys_engine.implementation.utils.constants import (
    EVALUATIONS_DIR,
    QUESTION_BREAK,
    QUESTION_TAIL_CHARS,
    QUESTION_TAIL_WORDS,
    ROLE_SUBJECT,
    SENTENCE_END_ABBREVIATIONS,
    VOLLEY_BREAK_ON,
    VOLLEY_MIN_OTHER_CHARS,
    VOLLEY_MIN_OTHER_WORDS,
)
from onolys_engine.implementation.utils.errors import ConfigError, InputError


def _words(text: str) -> int:
    """Count chunks separated by any whitespace for the turn length threshold."""
    return len(text.split())


def _spaceless_script(text: str) -> bool:
    """Detect text with at least half its letters in Thai, Japanese kana or Han."""
    letters = [c for c in text if c.isalpha()]

    def relevant(c: str) -> bool:
        n = ord(c)
        return (
            0x0E00 <= n <= 0x0E7F  # Thai
            or 0x3040 <= n <= 0x30FF  # Hiragana / Katakana
            or 0x31F0 <= n <= 0x31FF  # Katakana extensions
            or 0xFF66 <= n <= 0xFF9D  # half-width Katakana
            or unicodedata.name(c, "").startswith(
                ("CJK UNIFIED IDEOGRAPH", "CJK COMPATIBILITY IDEOGRAPH")
            )
        )
    return bool(letters) and sum(relevant(c) for c in letters) * 2 >= len(letters)


def _size(text: str) -> tuple[int, bool]:
    """Measure in non-space characters for those scripts and in words otherwise."""
    spaceless = _spaceless_script(text)
    return (sum(not c.isspace() for c in text) if spaceless else _words(text)), spaceless


def _asks_question(text: str) -> bool:
    # A short tail after the final question is still a direct question.
    """Allow a short tail after the last question mark, ignoring trailing quote marks."""
    text = text.rstrip()
    while text and (text[-1] in "\"'" or unicodedata.category(text[-1]) in {"Pe", "Pf"}):
        text = text[:-1].rstrip()
    last = max(text.rfind(marker) for marker in ("?", "？", "؟"))
    if last < 0:
        return False
    tail = text[last + 1:].strip()
    size, spaceless = _size(tail)
    return size <= (QUESTION_TAIL_CHARS if spaceless else QUESTION_TAIL_WORDS)


@dataclass(frozen=True)
class SegmentParams:
    """The `segment.volleys` knobs of an evaluation's pipeline."""

    min_other_words: int = VOLLEY_MIN_OTHER_WORDS
    min_other_chars: int = VOLLEY_MIN_OTHER_CHARS
    break_on: list[str] = field(default_factory=lambda: list(VOLLEY_BREAK_ON))


def segment_params(evaluation: str) -> SegmentParams:
    """The `segment.volleys` `with:` values of the named evaluation's pipeline.yaml (also inside
    `repeat`/`parallel`). Raises `ConfigError` if the pipeline has no such step."""
    from onolys_engine.implementation.core.loader import (  # lazy: the loader imports the steps
        calls_of,
        load_pipeline,
    )

    folder = EVALUATIONS_DIR / str(evaluation)
    if not folder.is_dir():
        raise InputError(f"unknown evaluation {str(evaluation)!r}")
    for call in calls_of(load_pipeline(folder).entries):
        if call.step.name == "segment.volleys":
            return SegmentParams(**call.with_)
    raise ConfigError(f"evaluation {str(evaluation)!r} has no segment.volleys step")


def build_volleys(turns: list[RoleTurn], params: SegmentParams) -> list[Volley]:
    """Keep facilitative input inside volleys (manual pp.13, 15-16).

    A volley ends at another speaker's substantial turn, or (`break_on: [question]`)
    at any reply to a direct question.
    """
    volleys: list[Volley] = []
    current: list[TranscriptTurn] = []

    def flush() -> None:
        nonlocal current
        if current:
            volleys.append(Volley(f"v{len(volleys) + 1}", current))
            current = []

    for rt in turns:
        if rt.role == ROLE_SUBJECT:
            current.append(rt.turn)
        else:
            size, spaceless = _size(rt.turn.text)
            if size >= (params.min_other_chars if spaceless else params.min_other_words) or (
                QUESTION_BREAK in params.break_on and current and _asks_question(current[-1].text)
            ):
                flush()
    flush()
    return volleys


@step("segment.volleys", reads={"turns"}, writes={"volleys"}, segment="volley")
def volleys(
    state: State,
    min_other_words: int = VOLLEY_MIN_OTHER_WORDS,
    min_other_chars: int = VOLLEY_MIN_OTHER_CHARS,
    break_on: list[str] = list(VOLLEY_BREAK_ON),  # noqa: B006 (never mutated)
) -> State:
    """Group clinician turns using the configured reply length and question breaks."""
    state.volleys = build_volleys(
        state.turns, SegmentParams(min_other_words, min_other_chars, break_on)
    )
    return state


@step("segment.split_on_reflection", reads={"turns", "volleys", "instances"},
      writes={"volleys", "instances"})
def split_on_reflection(state: State, group: str) -> State:
    """End a volley at a client reply to the preceding turn's final coded reflection.

    Use selected conversation order and located utterance offsets. Replace run-local lists
    so repeated runs keep the original pre-code volleys and evidence untouched.
    """
    reflection = set(state.ctx.protocol.data["groups"][group])
    positions = {rt.turn.id: i for i, rt in enumerate(state.turns)}
    last = {}
    for instance in state.instances:
        if instance.code is None:
            continue
        previous = last.get(instance.turn_id)
        if previous is None or (instance.start, instance.end) > (previous.start, previous.end):
            last[instance.turn_id] = instance

    result = []
    destination = {}
    for volley in state.volleys:
        parts = [[]]
        for turn in volley.turns:
            if parts[-1]:
                preceding = parts[-1][-1]
                utterance = last.get(preceding.id)
                gap = state.turns[positions[preceding.id] + 1:positions[turn.id]]
                if (utterance is not None and utterance.code in reflection
                        and any(rt.role != ROLE_SUBJECT for rt in gap)):
                    parts.append([])
            parts[-1].append(turn)
        for index, turns in enumerate(parts, start=1):
            identifier = volley.id if index == 1 else f"{volley.id}.{index}"
            result.append(Volley(identifier, turns))
            destination.update({turn.id: identifier for turn in turns})
    state.volleys = result
    state.instances = [instance.model_copy(update={"volley_id": destination[instance.turn_id]})
                       for instance in state.instances]
    return state


_SENTENCES = pysbd.Segmenter(language="en", clean=False, char_span=True)
_ABBREVIATION_END = re.compile(
    r"\b(?:" + "|".join(map(re.escape, SENTENCE_END_ABBREVIATIONS)) + r")\.(?=\s)", re.I
)
# `!`/`?` (and closing quotes/brackets) followed by whitespace end a part whatever the next
# letter's case; pysbd misses "oh! i see". A full stop before lowercase is not cut: it cannot be
# told from an abbreviation or initial ("e.g. this", "Dr. lee").
_EXCLAIM_END = re.compile(r"[!?！？؟]+[\"'”’)\]]*(?=\s)")


def _cut_points(text: str) -> list[int]:
    """Offsets where one part ends and the next begins; the last is `len(text)`."""
    cuts = {span.end for span in _SENTENCES.segment(text)}
    cuts.update(m.end() for m in _ABBREVIATION_END.finditer(text))
    cuts.update(m.end() for m in _EXCLAIM_END.finditer(text))
    for i, char in enumerate(text):
        if char in ";:":
            inside_number = (
                0 < i < len(text) - 1 and text[i - 1].isdigit() and text[i + 1].isdigit()
            )
            if not inside_number:
                cuts.add(i + 1)
        elif char in "—–":
            cuts.add(i + 1)
        elif char == "-" and text[i - 1:i] == " " and text[i + 1:i + 2] == " ":
            cuts.add(i + 1)
    cuts.add(len(text))
    return sorted(c for c in cuts if 0 < c <= len(text))


def split_turn(text: str) -> list[tuple[int, int]]:
    """Trimmed (start, end) spans that tile the text, leaving out whitespace-only pieces.

    A piece with no letter or digit (a lone `;`, a leading dash) joins a neighbour: the next
    piece when it is a leading dash, else the previous one."""
    spans: list[tuple[int, int]] = []
    start, carry = 0, None
    for cut in _cut_points(text):
        piece = text[start:cut]
        stripped = piece.strip()
        start_of_piece = start
        start = cut
        if not stripped:
            continue
        begin = start_of_piece + len(piece) - len(piece.lstrip())
        end = begin + len(stripped)
        if carry is not None:
            begin, carry = carry, None
        if any(c.isalnum() for c in stripped):
            spans.append((begin, end))
        elif stripped[0] in "—–-":
            carry = begin
        elif spans:
            spans[-1] = (spans[-1][0], end)
        else:
            carry = begin
    if carry is not None:
        if spans:
            spans[-1] = (spans[-1][0], len(text.rstrip()))
        else:
            spans.append((carry, len(text.rstrip())))
    return spans


def split_parts(text: str, turn_id: str, turn_no: int, volley_id: str) -> list[Part]:
    """Build parts with stable ids from a turn's transcript position and exact text."""
    return [
        Part(f"p{turn_no}.{part_no}", turn_id, volley_id, start, end, text[start:end])
        for part_no, (start, end) in enumerate(split_turn(text), start=1)
    ]


@step("segment.parts", reads={"turns", "volleys"}, writes={"parts"}, needs={"volleys"},
      segment="parts")
def parts(state: State) -> State:
    """Split each volley's subject turns into parts (sentences, clauses) with exact offsets."""
    position = {t.id: n for n, t in enumerate(state.request.transcript.turns, start=1)}
    state.parts = [
        part
        for volley in state.volleys
        for turn in volley.turns
        for part in split_parts(turn.text, turn.id, position[turn.id], volley.id)
    ]
    return state
