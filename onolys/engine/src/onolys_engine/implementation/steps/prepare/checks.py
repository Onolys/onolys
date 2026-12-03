"""Check the coded portion during preflight and the evaluation inputs during the run."""

from onolys_engine.implementation.core.runner import step
from onolys_engine.implementation.core.spans import validate_portion_limits
from onolys_engine.implementation.core.state import State
from onolys_engine.implementation.scoring.result import ResultWarning
from onolys_engine.implementation.steps.prepare.prepare import language_of
from onolys_engine.implementation.utils.constants import (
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
from onolys_engine.implementation.utils.errors import InputError, SessionTooLong

ROLE_NAMES = {ROLE_SUBJECT: "subject", ROLE_OTHER: "other-speaker"}


def _duration(state: State) -> int | None:
    """Use the selected span's elapsed milliseconds when available."""
    return state.span.selected_duration_ms if state.span else None


def _require_duration_limit(state: State) -> None:
    """Reject timed portions over the coding limit and ask for a narrower span."""
    duration = _duration(state)
    if duration is not None and duration > MITI_MAX_CODED_MINUTES * MS_PER_MINUTE:
        raise SessionTooLong(
            f"duration_max: session longer than {MITI_MAX_CODED_MINUTES:g} min; "
            "supply a narrower coded_span"
        )


@step("checks.portion_limits", reads={"span", "turns"}, early=True)
def portion_limits(state: State) -> State:
    """Reject an oversized coded portion: words first, then duration."""
    validate_portion_limits([rt.turn for rt in state.turns], max_words=MITI_MAX_CODED_WORDS)
    _require_duration_limit(state)
    return state


@step("checks.short_session", reads={"span"}, writes={"warnings"}, early=True)
def short_session(state: State) -> State:
    """Warn when the selected span's known duration is below the minimum."""
    duration = _duration(state)
    if duration is not None and duration < MITI_SHORT_SESSION_MINUTES * MS_PER_MINUTE:
        state.warnings.append(ResultWarning(
            code=SHORT_SESSION_CODE,
            detail=f"duration_min: session shorter than {MITI_SHORT_SESSION_MINUTES:g} min",
        ))
    return state


def require_change_goal(state: State) -> State:
    """Raise an input error if the request leaves the session goal empty."""
    if not state.request.change_goal:
        raise InputError("change_goal: parameter 'change_goal' is required")
    return state


def _require_turns(state: State, role: str, minimum: int) -> None:
    """Raise an input error when a speaker role has too few selected turns."""
    found = sum(rt.role == role for rt in state.turns)
    if found < minimum:
        raise InputError(
            f"min_{role}_turns: fewer than {minimum} {ROLE_NAMES[role]} turns ({found})"
        )


@step("checks.miti_readiness", reads={"request", "transcript", "turns"}, writes={"warnings"},
      requires_change_goal=True)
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
