"""Input checks: each raises (`severity: error`) or adds a warning."""

import pytest
from helpers.builders import role_turns, turn
from helpers.demo import make_state

from onolys_engine.errors import InputError, SessionTooLong
from onolys_engine.scoring.span import SpanChoice
from onolys_engine.steps import checks
from onolys_engine.transcript_v1 import Transcript

pytestmark = pytest.mark.unit


def state_with(spec=None, duration_ms=None, **request):
    state = make_state("unused", **request)
    if spec is not None:
        state.turns = role_turns(spec)
    state.span = SpanChoice(None, "whole", None, "s", selected_duration_ms=duration_ms)
    return state


def minutes(n):
    return n * 60_000


def test_duration_max_raises_session_too_long_over_the_limit():
    with pytest.raises(SessionTooLong, match="duration_max.*narrower coded_span") as err:
        checks.duration_max(state_with(duration_ms=minutes(25) + 1), minutes=25)
    assert err.value.code == "session_too_long"
    checks.duration_max(state_with(duration_ms=minutes(25)), minutes=25)  # the limit is allowed
    checks.duration_max(state_with(duration_ms=None), minutes=25)  # untimed: nothing to check


def test_duration_max_as_a_warning_keeps_the_pipelines_wording():
    state = checks.duration_max(
        state_with(duration_ms=minutes(27)), minutes=26, severity="warn"
    )
    (w,) = state.warnings
    assert w.code == "session_too_long"
    assert w.detail == "duration_max: session longer than 26 min; supply a narrower coded_span"


def test_duration_min_warns_by_default_and_can_raise():
    state = checks.duration_min(state_with(duration_ms=minutes(5)), minutes=10)
    assert [w.code for w in state.warnings] == ["short_session"]
    assert "duration_min" in state.warnings[0].detail
    assert checks.duration_min(state_with(duration_ms=minutes(10)), minutes=10).warnings == []
    with pytest.raises(InputError, match="duration_min"):
        checks.duration_min(state_with(duration_ms=minutes(5)), minutes=10, severity="error")


@pytest.mark.parametrize(("words", "ok"), [(6000, True), (6001, False)])
def test_portion_words_limit_boundary(words, ok):
    turns = [turn(str(i), "AB"[i % 2], " ".join(["word"] * (words // 10 + (i < words % 10))))
             for i in range(10)]
    state = state_with(duration_ms=None, transcript=Transcript(turns=turns))
    state.turns = role_turns([(t.speaker, t.text) for t in turns])
    if ok:
        checks.portion_words(state, max=6000)
    else:
        with pytest.raises(SessionTooLong, match="narrower coded_span") as err:
            checks.portion_words(state, max=6000)
        assert err.value.code == "session_too_long"


def test_param_required():
    with pytest.raises(InputError, match="change_goal"):
        checks.param_required(state_with(), name="change_goal")
    assert checks.param_required(state_with(change_goal="g"), name="change_goal").warnings == []
    state = checks.param_required(state_with(), name="change_goal", severity="warn")
    assert [w.code for w in state.warnings] == ["missing_param"]


def test_min_turns_by_role():
    spec = [("A", "x"), ("B", "y"), ("A", "z")]
    checks.min_turns(state_with(spec), role="subject", n=2)
    with pytest.raises(InputError, match="min_subject_turns.*fewer than 3 subject"):
        checks.min_turns(state_with(spec), role="subject", n=3)
    with pytest.raises(InputError, match="min_other_turns.*other-speaker"):
        checks.min_turns(state_with(spec), role="other", n=2)


def test_client_speaks_first_warns_once_for_the_opening_clinician_turns():
    state = checks.client_speaks_first(state_with([("A", "a"), ("A", "b"), ("B", "c"), ("A", "d")]))
    (w,) = state.warnings
    assert (w.code, w.severity) == ("reflection_before_client_speech", "info")
    assert "t0" in w.detail and "t1" in w.detail and "t3" not in w.detail


def test_client_speaks_first_is_silent_otherwise():
    assert checks.client_speaks_first(state_with([("B", "a"), ("A", "b")])).warnings == []
    assert checks.client_speaks_first(state_with([])).warnings == []


@pytest.mark.parametrize(("language", "warns"), [("en", False), ("en-US", False), ("de", True)])
def test_language_warns_when_not_validated(language, warns):
    state = checks.language(state_with(language=language), validated=["en"])
    assert [w.code for w in state.warnings] == (["language_not_validated"] if warns else [])


def test_early_checks_are_registered_as_early_steps():
    from onolys_engine.runner import STEPS

    early = {n for n, s in STEPS.items() if s.early}
    assert {"checks.duration_max", "checks.duration_min", "checks.portion_words",
            "prepare.select_span"} <= early
    assert "checks.min_turns" not in early

