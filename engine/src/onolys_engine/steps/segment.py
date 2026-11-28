"""Segment the selected turns into volleys: uninterrupted subject speech, with the facilitative
input of others kept inside it (manual pp.13, 15-16)."""

import re
import unicodedata
from typing import Any

from onolys_engine.constants import (
    CLIENT_CONTEXT_CHARS,
    CLIENT_CONTEXT_TURNS,
    CLIENT_CONTEXT_WORDS,
    PREVIOUS_VOLLEY_WORDS,
    ROLE_SUBJECT,
)
from onolys_engine.models.volley import RoleTurn, Volley
from onolys_engine.runner import step
from onolys_engine.state import State
from onolys_engine.transcript import TranscriptTurn

QUESTION_BREAK = "question"
QUESTION_TAIL_WORDS = 3  # a short tail after the final question is still a direct question
QUESTION_TAIL_CHARS = 6  # ... for scripts written without spaces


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


def _last_words(text: str, limit: int) -> str:
    words = list(re.finditer(r"\S+", text))
    return text[words[-limit].start():] if len(words) > limit else text


def _client_context(texts: list[str]) -> list[str]:
    """Keep recent whole turns; truncate only an oversized newest turn."""
    kept = texts[-CLIENT_CONTEXT_TURNS:]
    while kept:
        size, spaceless = _size(" ".join(kept))
        limit = CLIENT_CONTEXT_CHARS if spaceless else CLIENT_CONTEXT_WORDS
        if size <= limit:
            return kept
        if len(kept) > 1:
            kept = kept[1:]
            continue
        text = kept[0]
        if spaceless:
            chars = [i for i, char in enumerate(text) if not char.isspace()]
            return [text[chars[-limit]:]]
        return [_last_words(text, limit)]
    return []


def build_volleys(
    turns: list[RoleTurn], min_other_words: int, min_other_chars: int, break_on: list[str]
) -> list[Volley]:
    """Keep facilitative input inside volleys (manual pp.13, 15-16).

    Context snapshots precede each volley's first subject turn. Retain others' history,
    including earlier facilitative input, across volleys and batches. A volley ends at another
    speaker's substantial turn, or (`break_on: [question]`) at any reply to a direct question.
    """
    volleys: list[Volley] = []
    current: list[TranscriptTurn] = []
    others: list[str] = []
    context: dict[str, Any] = {}

    def flush() -> None:
        nonlocal current
        if current:
            volleys.append(Volley(f"v{len(volleys) + 1}", current, context))
            current = []

    for rt in turns:
        if rt.role == ROLE_SUBJECT:
            if not current:
                previous = " ".join(t.text for t in volleys[-1].turns) if volleys else None
                context = {
                    "client_turns": _client_context(others),
                    "previous_clinician_volley": (
                        _last_words(previous, PREVIOUS_VOLLEY_WORDS) if previous else None
                    ),
                }
            current.append(rt.turn)
        else:
            others = [*others[-(CLIENT_CONTEXT_TURNS - 1):], rt.turn.text]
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
