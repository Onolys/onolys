"""Steps before any model call: role marking and span selection. Protocol-agnostic: the
`subject` and `other` roles only."""

from dataclasses import replace
from typing import Any

from onolys_engine.implementation.core.runner import step
from onolys_engine.implementation.core.spans import selected_duration_ms
from onolys_engine.implementation.core.state import RoleTurn, State
from onolys_engine.implementation.core.transcript_v1 import Transcript
from onolys_engine.implementation.scoring.result import ResultWarning
from onolys_engine.implementation.scoring.span import select_coded_span, select_turns
from onolys_engine.implementation.utils.constants import (
    MAX_SHOWN_INPUT_TURNS,
    ROLE_OTHER,
    ROLE_SUBJECT,
    UNKNOWN_SPEAKER,
    UNKNOWN_SPEAKER_CODE,
)
from onolys_engine.implementation.utils.errors import InputError

SUBJECT = ROLE_SUBJECT
OTHER = ROLE_OTHER


def mark_roles(
    transcript: Transcript, speaker_map: dict[str, Any]
) -> tuple[list[RoleTurn], list[ResultWarning]]:
    """`speaker_map["subject"]` is the subject's speaker id. Every other speaker is `other`.
    If the map also names `other`, a speaker matching neither (or no speaker at all) is
    unknown: treated as other, with one `unknown_speaker` warning."""
    subject = speaker_map.get(SUBJECT)
    if not subject:
        raise InputError("speaker_map.subject is required")
    other = speaker_map.get(OTHER)
    out: list[RoleTurn] = []
    unknown: list[str] = []
    for t in transcript.turns:
        if t.speaker == subject:
            out.append(RoleTurn(t, SUBJECT))
            continue
        if t.speaker == UNKNOWN_SPEAKER or (other is not None and t.speaker != other):
            unknown.append(t.id)
        out.append(RoleTurn(t, OTHER))
    warnings = []
    if unknown:
        shown = ", ".join(unknown[:MAX_SHOWN_INPUT_TURNS])
        if len(unknown) > MAX_SHOWN_INPUT_TURNS:
            shown += " ..."
        warnings.append(
            ResultWarning(
                code=UNKNOWN_SPEAKER_CODE,
                affected_turn_count=len(unknown),
                detail=f"{len(unknown)} turn(s) with unknown speaker treated as other: {shown}",
            )
        )
    return out, warnings


def language_of(state: State) -> str:
    """The language the run codes: the request's, else the transcript's, else `und`."""
    lang = state.request.language
    if not lang or lang == "auto":
        lang = state.transcript.language
    return lang or "und"


@step(
    "prepare.mark_roles", reads={"request", "transcript", "span", "turns"},
    writes={"turns", "warnings"}, early=True, known_roles=True,
)
def mark_roles_step(state: State) -> State:
    """Assign roles within any chosen span and warn about unrecognized speakers."""
    turns, warnings = mark_roles(state.transcript, state.request.speaker_map)
    if state.span is not None and state.span.coded_span is not None:
        selected_ids = {rt.turn.id for rt in state.turns}
        turns = [rt for rt in turns if rt.turn.id in selected_ids]
    state.turns = turns
    state.warnings.extend(warnings)
    return state


@step("prepare.select_span", reads={"request", "turns"}, writes={"turns", "span", "warnings"},
      early=True)
def select_span(state: State) -> State:
    """Keep the turns of the caller's coded span (all, by default) and measure them.

    A turn is kept whole when it lies in the zero-based turn slice or overlaps the time range.
    Untimed turns are kept alongside timed ones; a fully untimed transcript rejects time ranges;
    a missing end timestamp falls back to the start timestamp.
    """
    request = state.request
    choice = select_coded_span(
        state.transcript, request.coded_span
    )
    span = choice.coded_span
    selected_ids = {turn.id for turn in select_turns(state.transcript, span)}
    selected = [rt for rt in state.turns if rt.turn.id in selected_ids]
    bounds = span.model_dump(exclude_none=True) if span else None
    duration = selected_duration_ms(state.transcript, [rt.turn for rt in selected], bounds)
    state.turns = selected
    state.span = replace(choice, selected_duration_ms=duration)
    state.warnings.extend(choice.warnings)
    return state
