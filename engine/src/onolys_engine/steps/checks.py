"""Input checks. A check either raises (`severity: error`) or adds a warning (`severity: warn`).

`duration_*` and `portion_words` need neither roles nor a model, so they are `early`:
`Engine.check_input` runs them before a run is reserved.
"""

from onolys_engine.constants import (
    LANGUAGE_NOT_VALIDATED_CODE,
    MAX_SHOWN_INPUT_TURNS,
    MISSING_PARAM_CODE,
    MS_PER_MINUTE,
    REFLECTION_BEFORE_CLIENT_SPEECH_CODE,
    ROLE_OTHER,
    ROLE_SUBJECT,
    SESSION_TOO_LONG_CODE,
    SHORT_SESSION_CODE,
)
from onolys_engine.errors import InputError, SessionTooLong
from onolys_engine.runner import step
from onolys_engine.scoring.result import ResultWarning
from onolys_engine.spans import validate_portion_limits
from onolys_engine.state import State
from onolys_engine.steps.prepare import language_of

ERROR = "error"
ROLE_NAMES = {ROLE_SUBJECT: "subject", ROLE_OTHER: "other-speaker"}


def _fail(
    state: State, check: str, severity: str, message: str, code: str = SHORT_SESSION_CODE,
    error: type[Exception] = InputError,
) -> State:
    """Raise `error` for `severity: error`, else add a warning `code`."""
    if severity == ERROR:
        raise error(f"{check}: {message}")
    state.warnings.append(ResultWarning(code=code, detail=f"{check}: {message}"))
    return state


def _duration(state: State) -> int | None:
    return state.span.selected_duration_ms if state.span else None


@step("checks.duration_max", reads={"span"}, writes={"warnings"}, early=True)
def duration_max(state: State, minutes: float, severity: str = ERROR) -> State:
    duration = _duration(state)
    if duration is None or duration <= minutes * MS_PER_MINUTE:
        return state
    return _fail(
        state, "duration_max", severity,
        f"session longer than {minutes:g} min; supply a narrower coded_span",
        code=SESSION_TOO_LONG_CODE, error=SessionTooLong,
    )


@step("checks.duration_min", reads={"span"}, writes={"warnings"}, early=True)
def duration_min(state: State, minutes: float, severity: str = "warn") -> State:
    duration = _duration(state)
    if duration is None or duration >= minutes * MS_PER_MINUTE:
        return state
    return _fail(state, "duration_min", severity, f"session shorter than {minutes:g} min")


@step("checks.portion_words", reads={"turns"}, writes=set(), early=True)
def portion_words(state: State, max: int) -> State:  # noqa: A002 - the pipeline key is `max`
    validate_portion_limits(
        [rt.turn for rt in state.turns], _duration(state), max_duration_ms=None, max_words=max
    )
    return state


@step("checks.param_required", reads={"request"}, writes={"warnings"})
def param_required(state: State, name: str, severity: str = ERROR) -> State:
    if getattr(state.request, name, None) not in (None, ""):
        return state
    return _fail(
        state, name, severity, f"parameter '{name}' is required", code=MISSING_PARAM_CODE
    )


@step("checks.min_turns", reads={"turns"}, writes={"warnings"})
def min_turns(state: State, role: str, n: int, severity: str = ERROR) -> State:
    found = sum(rt.role == role for rt in state.turns)
    if found >= n:
        return state
    return _fail(
        state, f"min_{role}_turns", severity,
        f"fewer than {n} {ROLE_NAMES.get(role, role)} turns ({found})",
    )


def _reflection_before_client(turns) -> list[str]:
    opening = []
    for rt in turns:
        if rt.role == ROLE_OTHER:
            break
        opening.append(rt.turn.id)
    return opening


@step("checks.client_speaks_first", reads={"turns"}, writes={"warnings"})
def client_speaks_first(state: State) -> State:
    """Warn when the subject speaks before any other speech in the span.

    A reflection responds to something the client has just said (manual p. 20), so a volley that
    opens the span with no earlier client turn cannot hold a valid reflection. Codes are not
    known at input time, so the structural condition is flagged; the code pass may still code
    such a volley. Never includes transcript text.
    """
    opening = _reflection_before_client(state.turns)
    if opening:
        shown = ", ".join(opening[:MAX_SHOWN_INPUT_TURNS])
        if len(opening) > MAX_SHOWN_INPUT_TURNS:
            shown += " ..."
        state.warnings.append(ResultWarning(
            code=REFLECTION_BEFORE_CLIENT_SPEECH_CODE,
            severity="info",
            detail=(
                f"clinician speech precedes any client speech (turns {shown}); "
                "reflections there cannot respond to the client"
            ),
        ))
    return state


@step("checks.language", reads={"request", "transcript"}, writes={"warnings"})
def language(state: State, validated: list[str]) -> State:
    """Info warning when the run's language is not one the evaluation was validated for.
    `validated` lists language-code prefixes (`en` covers `en-US`)."""
    lang = language_of(state)
    if not any(lang.lower().startswith(prefix) for prefix in validated):
        state.warnings.append(ResultWarning(
            code=LANGUAGE_NOT_VALIDATED_CODE, severity="info",
            detail=f"language {lang} is not validated for this engine",
        ))
    return state


