"""Turns marked with a role, and the volleys they are grouped into."""

from dataclasses import dataclass

from onolys_engine.transcript import TranscriptTurn


@dataclass(frozen=True)
class RoleTurn:
    turn: TranscriptTurn
    role: str  # "subject" | "other"


@dataclass(frozen=True)
class Volley:
    id: str  # v1..vN
    # subject turns, possibly separated by facilitative input from others
    turns: list[TranscriptTurn]
