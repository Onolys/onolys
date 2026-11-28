"""Steps before any model call: role marking and span selection. Protocol-agnostic: the
`subject` and `other` roles only."""

from dataclasses import replace
from typing import Any

from onolys_engine.constants import (
    MAX_SHOWN_INPUT_TURNS,
    ROLE_OTHER,
    ROLE_SUBJECT,
    UNKNOWN_SPEAKER_CODE,
)
from onolys_engine.errors import InputError, InvalidCodedSpan
from onolys_engine.models.result import ResultWarning
from onolys_engine.models.volley import RoleTurn
from onolys_engine.runner import step
from onolys_engine.scoring.span import select_coded_span
from onolys_engine.spans import selected_duration_ms
from onolys_engine.state import State
from onolys_engine.transcript import Transcript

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
        if t.speaker == "unknown" or (other is not None and t.speaker != other):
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
                detail=f"{len(unknown)} turn(s) with unknown speaker treated as other: {shown}",
            )
        )
    return out, warnings


def select_turns(
    turns: list[RoleTurn], coded_span: dict[str, Any] | None
) -> tuple[list[RoleTurn], list[ResultWarning]]:
    """Keep whole turns in a zero-based slice or overlapping a time range.

    Untimed turns are kept alongside timed turns; a fully untimed transcript rejects time
    ranges. A missing end timestamp falls back to the start timestamp.
    """
    if coded_span is None:
        return list(turns), []
    span = select_coded_span(Transcript(turns=[rt.turn for rt in turns]), "", coded_span).coded_span
    if span.start_turn is not None:
        return turns[span.start_turn:span.end_turn], []
    kept = []
    for rt in turns:
        start = rt.turn.start_ms
        if start is None:
            kept.append(rt)
            continue
        end = rt.turn.end_ms if rt.turn.end_ms is not None else start
        if start < span.end_ms and end > span.start_ms:
            kept.append(rt)
    if not kept:
        raise InvalidCodedSpan("invalid_coded_span: time range selects no turns")
    return kept, []


def language_of(state: State) -> str:
    """The language the run codes: the request's, else the transcript's, else `und`."""
    lang = state.request.language
    if not lang or lang == "auto":
        lang = state.transcript.language
    return lang or "und"


@step("prepare.mark_roles", reads={"request", "transcript"}, writes={"turns", "warnings"})
def mark_roles_step(state: State) -> State:
    turns, warnings = mark_roles(state.transcript, state.request.speaker_map)
    state.turns = turns
    state.warnings.extend(warnings)
    return state


@step("prepare.select_span", reads={"request", "turns"}, writes={"turns", "span", "warnings"},
      early=True)
def select_span(state: State) -> State:
    """Keep the turns of the caller's coded span (all, by default) and measure them."""
    request = state.request
    choice = select_coded_span(
        state.transcript, request.seed or state.ctx.request_id, request.coded_span
    )
    bounds = choice.coded_span.model_dump(exclude_none=True) if choice.coded_span else None
    selected, warnings = select_turns(state.turns, bounds)
    duration = selected_duration_ms(state.transcript, [rt.turn for rt in selected], bounds)
    state.turns = selected
    state.span = replace(choice, selected_duration_ms=duration)
    state.warnings.extend([*warnings, *choice.warnings])
    return state
