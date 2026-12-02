"""Small builders shared by tests: instances, turns and role-marked turns."""

from onolys_engine.implementation.core.state import RoleTurn
from onolys_engine.implementation.core.transcript_v1 import Transcript, TranscriptTurn
from onolys_engine.implementation.scoring.result import Instance


def inst(i, code, volley="v1", turn="t1", start=0, end=5, **over) -> Instance:
    """A counted instance with text-order position `i`."""
    base = dict(
        id=f"i{i}", volley_id=volley, turn_id=turn, start=start, end=end,
        quote="q", code=code, counted=True, rationale="r",
    )
    return Instance(**{**base, **over})


def turn(id, speaker="A", text="synthetic words here", **kw) -> TranscriptTurn:
    return TranscriptTurn(id=id, speaker=speaker, text=text, **kw)


def role_turns(spec, subject="A") -> list[RoleTurn]:
    """`spec` is `[(speaker, text), ...]`; the subject speaker is `subject`, the rest `other`."""
    return [
        RoleTurn(turn(f"t{i}", s, text), "subject" if s == subject else "other")
        for i, (s, text) in enumerate(spec)
    ]


def session(total_s: int, step_s: int = 60) -> Transcript:
    """Alternating A/B turns every `step_s` seconds; the last turn ends at `total_s`."""
    turns, t, i = [], 0, 0
    while t < total_s:
        end = min(t + step_s, total_s)
        turns.append(
            turn(f"t{i}", "A" if i % 2 == 0 else "B", "x y z", start_ms=t * 1000, end_ms=end * 1000)
        )
        t, i = end, i + 1
    return Transcript(turns=turns)
