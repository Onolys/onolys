"""Check the coded portion during preflight and the evaluation inputs during the run."""

from onolys_engine.constants import (
    LANGUAGE_NOT_VALIDATED_CODE,
    MITI_MAX_CODED_MINUTES,
    MITI_MAX_CODED_WORDS,
    MITI_MIN_CLIENT_TURNS,
    MITI_MIN_CLINICIAN_TURNS,
    MITI_SHORT_SESSION_MINUTES,
    MITI_VALIDATED_LANGUAGE_PREFIXES,
    MS_PER_MINUTE,
    ROLE_OTHER,
    ROLE_SUBJECT,
    SHORT_SESSION_CODE,
)
from onolys_engine.errors import InputError, SessionTooLong
from onolys_engine.runner import step
from onolys_engine.scoring.result import ResultWarning
from onolys_engine.spans import validate_portion_limits
from onolys_engine.state import State
from onolys_engine.steps.prepare import language_of

ROLE_NAMES = {ROLE_SUBJECT: "subject", ROLE_OTHER: "other-speaker"}


def _duration(state: State) -> int | None:
    return state.span.selected_duration_ms if state.span else None


def _require_duration_limit(state: State, max_minutes: int) -> None:
    duration = _duration(state)
    if duration is not None and duration > max_minutes * MS_PER_MINUTE:
        raise SessionTooLong(
            f"duration_max: session longer than {max_minutes:g} min; supply a narrower coded_span"
        )


@step("checks.portion_limits", reads={"span", "turns"}, early=True)
def portion_limits(
    state: State, max_minutes: int = MITI_MAX_CODED_MINUTES, duration_first: bool = False,
) -> State:
    """Reject an oversized coded portion in the evaluation's limit-check order."""
    if duration_first:
        _require_duration_limit(state, max_minutes)
    validate_portion_limits([rt.turn for rt in state.turns], max_words=MITI_MAX_CODED_WORDS)
    if not duration_first:
        _require_duration_limit(state, max_minutes)
    return state


@step("checks.short_session", reads={"span"}, writes={"warnings"}, early=True)
def short_session(state: State) -> State:
    duration = _duration(state)
    if duration is not None and duration < MITI_SHORT_SESSION_MINUTES * MS_PER_MINUTE:
        state.warnings.append(ResultWarning(
            code=SHORT_SESSION_CODE,
            detail=f"duration_min: session shorter than {MITI_SHORT_SESSION_MINUTES:g} min",
        ))
    return state


@step("checks.change_goal", reads={"request"})
def require_change_goal(state: State) -> State:
    if not state.request.change_goal:
        raise InputError("change_goal: parameter 'change_goal' is required")
    return state


def _require_turns(state: State, role: str, minimum: int) -> None:
    found = sum(rt.role == role for rt in state.turns)
    if found < minimum:
        raise InputError(
            f"min_{role}_turns: fewer than {minimum} {ROLE_NAMES[role]} turns ({found})"
        )


@step("checks.miti_readiness", reads={"request", "transcript", "turns"}, writes={"warnings"})
def miti_readiness(state: State) -> State:
    """Require a change goal and enough turns, then warn about unvalidated languages."""
    require_change_goal(state)
    _require_turns(state, ROLE_SUBJECT, MITI_MIN_CLINICIAN_TURNS)
    _require_turns(state, ROLE_OTHER, MITI_MIN_CLIENT_TURNS)

    lang = language_of(state)
    if not lang.lower().startswith(MITI_VALIDATED_LANGUAGE_PREFIXES):
        state.warnings.append(ResultWarning(
            code=LANGUAGE_NOT_VALIDATED_CODE, severity="info",
            detail=f"language {lang} is not validated for this engine",
        ))
    return state
