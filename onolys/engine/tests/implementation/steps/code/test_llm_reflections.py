"""`llm.judge_reflections`: a second call re-decides only sr vs cr on located reflections."""

import pytest
import yaml
from helpers.builders import role_turns
from helpers.demo import make_state, user_json

from onolys_engine.implementation.core.protocol import load_protocol
from onolys_engine.implementation.llm import FixtureClient, LLMBadOutput
from onolys_engine.implementation.scoring.result import Instance
from onolys_engine.implementation.steps.code.llm_reflections import (
    NO_MARKER_REASON,
    judge_reflections,
)
from onolys_engine.implementation.utils.constants import EVALUATIONS_DIR, SENTENCE_MAX, SHARED_DIR
from onolys_engine.implementation.utils.errors import StepFailed

pytestmark = pytest.mark.unit

MITI = EVALUATIONS_DIR / "miti"
ARGS = dict(prompt="prompts/reflections.md", group="reflection")
TURNS = [
    ("B", "I keep meaning to walk and I never do."),
    ("B", "Mornings are the worst."),
    ("A", "You want to walk and mornings get in the way. The gym opens at six."),
    ("B", "Yes, exactly."),
    ("A", "So walking matters to you."),
    ("B", "It does, for my kids."),
]


def inst(n, turn_id, quote, code):
    return Instance(id=f"i{n}", volley_id="v1", turn_id=turn_id, start=0, end=len(quote),
                    quote=quote, code=code, counted=True, rationale="from the code pass")


def instances():
    return [
        inst(1, "t2", "You want to walk and mornings get in the way.", "sr"),
        inst(2, "t2", "The gym opens at six.", "gi"),
        inst(3, "t4", "So walking matters to you.", "cr"),
    ]


def judged(*items):
    return {"items": [{"item": n, "markers": markers, "label": label}
                      for n, label, markers in items]}


def state_with(llm, insts=None):
    state = make_state(SHARED_DIR, llm=llm, protocol=load_protocol("miti-4.2.1"), change_goal="walk")
    state.turns = role_turns(TURNS)
    state.instances = instances() if insts is None else insts
    return state


async def test_switches_only_sr_cr_and_keeps_the_judges_reason():
    reply = judged((0, "cr", [{"marker": "direction", "reason": "Points to mornings as the barrier."}]),
                   (1, "sr", []))
    state = await judge_reflections(state_with(FixtureClient(replies=lambda req: reply)), **ARGS)
    by_id = {i.id: i for i in state.instances}
    assert (by_id["i1"].code, by_id["i1"].rationale) == ("cr", "Points to mornings as the barrier.")
    assert (by_id["i3"].code, by_id["i3"].rationale) == ("sr", NO_MARKER_REASON)
    assert by_id["i2"].code == "gi" and by_id["i2"].rationale == "from the code pass"
    assert [i.quote for i in state.instances] == [i.quote for i in instances()]


async def test_sends_only_reflections_with_text_around_their_turn():
    client = FixtureClient(replies=lambda req: judged((0, "sr", []), (1, "cr", [])))
    await judge_reflections(state_with(client), **ARGS)
    [req] = client.received
    items = user_json(req)["items"]
    assert [i["reflection"] for i in items] == ["You want to walk and mornings get in the way.",
                                                "So walking matters to you."]
    assert items[0]["client_before"] == "I keep meaning to walk and I never do. Mornings are the worst."
    assert items[0]["client_after"] == "Yes, exactly."
    assert items[1]["clinician_turn"] == "So walking matters to you."
    assert items[1]["client_after"] == "It does, for my kids."


async def test_the_prompt_carries_only_reflection_definitions_and_manual_rules():
    client = FixtureClient(replies=lambda req: judged((0, "sr", []), (1, "cr", [])))
    await judge_reflections(state_with(client), **ARGS)
    system = client.received[0].messages[0].content
    assert "- sr (Simple Reflection)" in system and "- cr (Complex Reflection)" in system
    assert "- gi (" not in system
    assert '"This is the last straw for you." -> cr' in system


async def test_an_item_the_judge_skips_keeps_its_code():
    state = await judge_reflections(state_with(FixtureClient(replies=lambda req: judged())), **ARGS)
    assert state.instances == instances()
    [warning] = state.warnings
    assert warning.code == "reflection_judgment_missing"
    assert warning.detail == "Reflection judge omitted 2 item(s). Their original codes were kept."


async def test_a_clipped_reason_keeps_the_quote_and_emits_a_warning():
    long_reason = "New interpretation. " * SENTENCE_MAX
    reply = judged((0, "cr", [{"marker": "direction", "reason": long_reason}]), (1, "cr", []))
    state = await judge_reflections(state_with(FixtureClient(replies=lambda req: reply)), **ARGS)
    assert state.instances[0].code == "cr"
    assert state.instances[0].quote == instances()[0].quote
    assert 0 < len(state.instances[0].rationale) <= SENTENCE_MAX
    [warning] = state.warnings
    assert (warning.code, warning.item_id, warning.severity) == ("text_truncated", "cr", "info")
    assert long_reason not in warning.detail


async def test_no_reflections_means_no_call():
    client = FixtureClient(replies=lambda req: pytest.fail("no call expected"))
    state = await judge_reflections(state_with(client, [inst(2, "t2", "The gym opens at six.", "gi")]),
                                    **ARGS)
    assert client.received == [] and state.instances[0].code == "gi"


async def test_bad_output_twice_fails_the_run():
    with pytest.raises(StepFailed):
        await judge_reflections(state_with(FixtureClient(error=LLMBadOutput("bad"))), **ARGS)


def test_miti_judges_reflections_after_coding_and_before_the_reflection_split():
    steps = yaml.safe_load((MITI / "pipeline.yaml").read_text("utf-8"))["steps"]
    body = [s.get("use") for s in next(s for s in steps if "repeat" in s)["steps"]]
    assert body.index("llm.judge_reflections") == body.index("segment.split_on_reflection") - 1


def test_label_choices_come_from_the_protocol_group():
    from pydantic import ValidationError

    from onolys_engine.implementation.steps.common.replies import make_reflections_response_model

    group = load_protocol("miti-4.2.1").data["groups"]["reflection"]
    model = make_reflections_response_model(list(group))
    assert model.model_json_schema()["$defs"]["_Reflection"]["properties"]["label"]["enum"] == group
    other = make_reflections_response_model(["x", "y"])
    other.model_validate({"items": [{"item": 0, "markers": [], "label": "x"}]})
    with pytest.raises(ValidationError):
        other.model_validate({"items": [{"item": 0, "markers": [], "label": "sr"}]})
