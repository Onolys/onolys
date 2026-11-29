"""Segment the selected turns into volleys: uninterrupted subject speech, with the facilitative
input of others kept inside it (manual pp.13, 15-16)."""

import unicodedata

from onolys_engine.constants import (
    QUESTION_BREAK,
    QUESTION_TAIL_CHARS,
    QUESTION_TAIL_WORDS,
    ROLE_SUBJECT,
)
from onolys_engine.models.volley import RoleTurn, Volley
from onolys_engine.runner import step
from onolys_engine.scoring.coverage import coverage
from onolys_engine.state import State
from onolys_engine.transcript_v1 import TranscriptTurn


def _words(text: str) -> int:
    return len(text.split())


def _spaceless_script(text: str) -> bool:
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
    spaceless = _spaceless_script(text)
    return (sum(not c.isspace() for c in text) if spaceless else _words(text)), spaceless


def _asks_question(text: str) -> bool:
    # A short tail after the final question is still a direct question.
    text = text.rstrip()
    while text and (text[-1] in "\"'" or unicodedata.category(text[-1]) in {"Pe", "Pf"}):
        text = text[:-1].rstrip()
    last = max(text.rfind(marker) for marker in ("?", "？", "؟"))
    if last < 0:
        return False
    tail = text[last + 1:].strip()
    size, spaceless = _size(tail)
    return size <= (QUESTION_TAIL_CHARS if spaceless else QUESTION_TAIL_WORDS)


def build_volleys(
    turns: list[RoleTurn], min_other_words: int, min_other_chars: int, break_on: list[str]
) -> list[Volley]:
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
            if size >= (min_other_chars if spaceless else min_other_words) or (
                QUESTION_BREAK in break_on and current and _asks_question(current[-1].text)
            ):
                flush()
    flush()
    return volleys


@step("segment.volleys", reads={"turns"}, writes={"volleys"})
def volleys(
    state: State, min_other_words: int, min_other_chars: int, break_on: list[str]
) -> State:
    state.volleys = build_volleys(state.turns, min_other_words, min_other_chars, break_on)
    return state


@step("segment.split_on_reflection", reads={"turns", "volleys", "instances"},
      writes={"volleys", "instances", "coverage"})
def split_on_reflection(state: State, group: str) -> State:
    """End a volley at a client reply to the preceding turn's final coded reflection.

    Use selected conversation order and located utterance offsets. Replace run-local lists
    so repeated runs keep the original pre-code volleys and evidence untouched.
    """
    reflection = set(state.ctx.protocol.data["groups"][group])
    positions = {rt.turn.id: i for i, rt in enumerate(state.turns)}
    last = {}
    for instance in state.instances:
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
    state.coverage = coverage(state.volleys, state.instances)
    return state
