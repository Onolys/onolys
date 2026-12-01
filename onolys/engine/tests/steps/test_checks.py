"""Check warnings and role requirements at the end of each evaluation's input steps."""

from itertools import takewhile

import pytest
from helpers.builders import session, turn

from onolys_engine import Engine, RunOptions, RunRequest, Transcript
from onolys_engine.errors import InputError
from onolys_engine.runner import StepCall, run_entries

pytestmark = pytest.mark.unit

MITI_EVALUATIONS = ["miti", "miti-parts", "miti-jev"]
ONESHOT_EVALUATIONS = ["oneshot-single", "oneshot-split"]


async def prepare_input(evaluation, transcript, language="en"):
    engine = Engine.load(evaluation)
    request = RunRequest(
        transcript=transcript, speaker_map={"subject": "A", "other": "B"},
        change_goal="walk more", language=language,
    )
    state = engine._state(request, RunOptions(), None)
    entries = takewhile(
        lambda entry: isinstance(entry, StepCall) and entry.step.name != "segment.volleys",
        engine.pipeline.entries,
    )
    return await run_entries(list(entries), state)


@pytest.mark.parametrize("evaluation", MITI_EVALUATIONS)
async def test_short_duration_and_unvalidated_language_warn_in_order(evaluation):
    state = await prepare_input(evaluation, session(599), language="de")
    assert [(warning.code, warning.severity, warning.detail) for warning in state.warnings] == [
        ("short_session", "warning", "duration_min: session shorter than 10 min"),
        ("language_not_validated", "info", "language de is not validated for this engine"),
    ]


@pytest.mark.parametrize("evaluation", MITI_EVALUATIONS)
async def test_exact_minimum_duration_and_english_variant_pass(evaluation):
    state = await prepare_input(evaluation, session(600), language="en-US")
    assert state.warnings == []


@pytest.mark.parametrize("evaluation", MITI_EVALUATIONS)
@pytest.mark.parametrize(
    ("speakers", "message"),
    [
        ("AAAABB", "min_subject_turns: fewer than 5 subject turns"),
        ("AAAAABB", "min_other_turns: fewer than 3 other-speaker turns"),
    ],
)
async def test_role_requirements_stop_the_run_before_coding(evaluation, speakers, message):
    transcript = Transcript(turns=[turn(f"t{i}", speaker) for i, speaker in enumerate(speakers)])
    with pytest.raises(InputError, match=message):
        await prepare_input(evaluation, transcript)


@pytest.mark.parametrize("evaluation", ONESHOT_EVALUATIONS)
async def test_oneshots_accept_few_turns_and_skip_short_session_and_language_warnings(evaluation):
    state = await prepare_input(evaluation, session(120), language="de")
    assert state.warnings == []
