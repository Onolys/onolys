"""`llm.tips`: tips proposed by the model, validated in code."""

import json
import re

import pytest
from helpers.demo import make_state, user_json
from helpers.report_fixtures import load

from onolys_engine.implementation.core.protocol import load_protocol
from onolys_engine.implementation.core.transcript_v1 import Transcript
from onolys_engine.implementation.llm import (
    FixtureClient,
    FixtureMiss,
    LLMBadOutput,
    LLMRateLimited,
    LLMTimeout,
    LLMUnavailable,
)
from onolys_engine.implementation.report.config import load_report_config
from onolys_engine.implementation.scoring.result import MitiResult
from onolys_engine.implementation.steps.common.replies import Proposal
from onolys_engine.implementation.steps.prepare.prepare import mark_roles
from onolys_engine.implementation.steps.report.llm_tips import (
    LIMITS_MESSAGE,
    _clinician_turns,
    tips,
    validate_proposals,
)
from onolys_engine.implementation.utils.constants import SHARED_DIR

pytestmark = pytest.mark.unit

FOLDER = SHARED_DIR
Q = {
    "t4": "What makes walking more important to you right now?",
    "t6": "You want to be there for your kids",
    "t9": "Where would a walk fit best in your week?",
    "t11": "Three days a week at lunchtime feels doable to you.",
    "t13": "Why a six and not a three?",
    "t15": "Would it be helpful if I shared some ideas",
    "t17": "What would you like to",
}


@pytest.fixture(scope="module")
def transcript():
    return Transcript.model_validate(load("transcript.json"))


@pytest.fixture(scope="module")
def result():
    return MitiResult.model_validate(load("miti_result.json"))


def tip(item="cct", turn="t4", quote=None, alt="Try reflecting the goal first, then ask.", **kw):
    return {
        "item_id": item,
        "observation": kw.get("observation", "Onolys reads this as a closed prompt."),
        "quote": {"turn_id": turn, "text": quote if quote is not None else Q[turn]},
        "alternative": alt,
        "why_it_matters": kw.get("why", "Open wording invites more of the client's own reasons."),
    }


def good(n):
    specs = [("cct", "t4"), ("sst", "t6"), ("partnership", "t9"), ("empathy", "t11"),
             ("cr", "t13"), ("question", "t15"), ("gi", "t17")]
    return [tip(i, t, alt=f"Try option {k} in plain words.") for k, (i, t) in enumerate(specs[:n])]


def state_for(transcript, result, llm):
    state = make_state(
        FOLDER, llm=llm, protocol=load_protocol("miti-4.2.1"), transcript=transcript,
        speaker_map=load("speaker_map.json"), change_goal="walk more",
    )
    state.turns = mark_roles(transcript, state.request.speaker_map)[0]
    state.runs, state.aggregate = result.results, result.aggregate
    return state


async def run(replies, transcript, result):
    """`replies`: a list answered in order; an item is a list of tips, or an exception raised."""
    sent = []

    def handler(req):
        sent.append(req)
        r = replies[len(sent) - 1]
        return r if isinstance(r, BaseException) else {"tips": r}

    llm = FixtureClient(replies=handler)
    state = await tips(
        state_for(transcript, result, llm), prompt="prompts/tips.md", keep=7, show=3, report="report.yaml"
    )
    return state, sent


def codes(state):
    return [w.code for w in state.tip_warnings]


async def test_valid_seven_ranked_with_real_offsets(transcript, result):
    state, sent = await run([good(7)], transcript, result)
    assert len(sent) == 1 and sent[0].model == "mid"
    assert [t.rank for t in state.tips.valid] == [1, 2, 3, 4, 5, 6, 7]  # all seven are kept
    assert codes(state) == [] and len(state.tips.proposals) == 7
    turns = {t.id: t.text for t in transcript.turns}
    for t in state.tips.valid:
        assert turns[t.quote.turn_id][t.quote.start : t.quote.end] == t.quote.text


async def test_optional_idea_title_is_kept_and_untitled_tips_still_work(transcript, result):
    proposals = good(3)
    proposals[0]["title"] = "  Reflect the client's reasons first  "
    state, _ = await run([proposals], transcript, result)
    assert codes(state) == []
    assert state.tips.valid[0].title == "Reflect the client's reasons first"
    assert state.tips.valid[1].title is None


async def test_idea_title_obeys_the_tone_validation(transcript, result):
    bad = tip()
    bad["title"] = "You should have listened."
    state, _ = await run([[bad, *good(3)]], transcript, result)
    assert all(t.title != bad["title"] for t in state.tips.valid) and len(state.tips.valid) == 3


async def test_quote_is_replaced_by_the_actual_substring(transcript, result):
    sloppy = tip("cct", "t4", quote="what makes  walking more important to you right now")
    state, _ = await run([[sloppy, *good(3)[1:]]], transcript, result)
    first = state.tips.valid[0].quote
    assert first.text == "What makes walking more important to you right now"
    assert first.text == transcript.turns[3].text[first.start : first.end]


async def test_invented_quote_is_rejected(transcript, result):
    bad = tip("cct", "t4", quote="Have you considered joining a gym this month?")
    state, _ = await run([[bad, *good(3)], [bad]], transcript, result)
    assert all(t.quote.text != bad["quote"]["text"] for t in state.tips.valid)
    assert len(state.tips.valid) == 3


async def test_non_clinician_turn_is_rejected(transcript, result):
    client_tip = tip("cct", "t3", quote="I sit at a desk all day")
    state, _ = await run([[client_tip, *good(3)]], transcript, result)
    assert [t.quote.turn_id for t in state.tips.valid] == ["t4", "t6", "t9"]


async def test_unknown_item_and_unknown_turn_are_rejected(transcript, result):
    bad = [tip("nope", "t4"), tip("cct", "t99", quote="x"), *good(4)[1:]]
    state, _ = await run([bad], transcript, result)
    assert [t.item_id for t in state.tips.valid] == ["sst", "partnership", "empathy"]


async def test_banned_tone_is_rejected(transcript, result):
    bad = tip("cct", "t4", alt="You should have asked about the goal.")
    bad2 = tip("sst", "t6", observation="This was a mistake.")
    state, _ = await run([[bad, bad2, *good(5)[2:]]], transcript, result)
    assert [t.item_id for t in state.tips.valid] == ["partnership", "empathy", "cr"]


async def test_alternative_rules(transcript, result):
    empty = tip("cct", "t4", alt="   ")
    long = tip("sst", "t6", alt="One idea. Two ideas. Three ideas.")
    same = tip("partnership", "t9", alt=Q["t9"])
    two_ok = tip("empathy", "t11", alt="Name the feeling first. Then check it out.")
    state, _ = await run([[empty, long, same, two_ok, *good(7)[4:]]], transcript, result)
    assert [t.item_id for t in state.tips.valid] == ["empathy", "cr", "question", "gi"]


async def test_two_per_item_and_one_per_item_turn(transcript, result):
    a = tip("cct", "t4", alt="Alt a one.")
    dup = tip("cct", "t4", quote="important to you right now", alt="Alt b one.")
    b = tip("cct", "t6", alt="Alt c one.")
    c = tip("cct", "t9", alt="Alt d one.")  # a third for cct
    state, _ = await run([[a, dup, b, c, *good(5)[1:4]]], transcript, result)
    got = [(t.item_id, t.quote.turn_id) for t in state.tips.valid]
    assert got.count(("cct", "t4")) == 1 and sum(1 for i, _ in got if i == "cct") == 2
    assert len(got) == 5


async def test_retry_lists_violations_then_ships_fewer_tips(transcript, result):
    first = [good(1)[0], tip("cct", "t6", quote="made up words here")]
    state, sent = await run([first, [tip("sst", "t6")]], transcript, result)
    assert len(sent) == 2
    assert "violations" not in user_json(sent[0])
    violations = user_json(sent[1])["violations"]
    assert any(v["code"] == "quote_not_found" for v in violations)
    assert "made up words here" not in sent[1].messages[-1].content  # codes only
    assert [t.item_id for t in state.tips.valid] == ["cct", "sst"]
    assert codes(state) == ["fewer_tips"] and len(state.tips.proposals) == 3


async def test_retry_reaching_three_valid_has_no_warning(transcript, result):
    state, sent = await run([good(1), good(4)[1:]], transcript, result)
    assert len(state.tips.valid) == 4 and codes(state) == [] and len(sent) == 2


async def test_zero_valid_ships_none_with_fewer_tips(transcript, result):
    bad = [tip("cct", "t3", quote="I sit at a desk all day")]
    state, sent = await run([bad, bad], transcript, result)
    assert state.tips.valid == [] and codes(state) == ["fewer_tips"] and len(sent) == 2


@pytest.mark.parametrize("failure", [LLMTimeout, LLMRateLimited, LLMUnavailable])
async def test_a_transient_call_failure_marks_the_tips_stage(transcript, result, failure):
    state = state_for(transcript, result, FixtureClient(error=failure("unavailable")))
    state = await tips(state, prompt="prompts/tips.md", keep=7, show=3, report="report.yaml")
    assert state.tips.valid == [] and state.tips.proposals == [] and codes(state) == ["tips_failed"]
    assert "tips" in state.ctx.failed_stages


async def test_tips_propagates_programming_errors(transcript, result):
    failure = RuntimeError("unexpected bug")
    with pytest.raises(RuntimeError) as caught:
        await run([failure], transcript, result)
    assert caught.value is failure


@pytest.mark.parametrize(
    "failure_type,status,diagnostic",
    [
        (FixtureMiss, None, "FixtureMiss"),
        (LLMUnavailable, 401, "HTTP 401"),
        (LLMUnavailable, 403, "HTTP 403"),
    ],
)
async def test_tips_propagates_permanent_llm_errors_with_safe_context(
    transcript, result, failure_type, status, diagnostic,
):
    failure = failure_type("call failed")
    failure.http_status = status
    failure.provider_error = "private provider diagnostic"
    with pytest.raises(failure_type) as caught:
        await run([failure], transcript, result)
    assert caught.value is failure
    [note] = failure.__notes__
    assert note.startswith("Tips step failed on route 'mid'") and diagnostic in note
    assert "private provider diagnostic" not in note


async def test_bad_output_twice_is_tips_failed(transcript, result):
    bad = LLMBadOutput("truncated")
    state, sent = await run([bad, bad], transcript, result)
    assert len(sent) == 2 and state.tips.valid == [] and codes(state) == ["tips_failed"]


async def test_bad_output_then_good_recovers(transcript, result):
    state, _ = await run([LLMBadOutput("x"), good(3)], transcript, result)
    assert len(state.tips.valid) == 3 and codes(state) == []


async def test_prompt_has_no_clinician_rating_or_comparison(transcript, result):
    _, sent = await run([good(3)], transcript, result)
    req = sent[0]
    blob = json.dumps([m.content for m in req.messages], ensure_ascii=False).lower()
    for word in ("clinician_rating", "clinician rating", "diff", "differs", "flagged", "agree",
                 "within_one", "self-rating", "self_rating", "rating card"):
        assert not re.search(rf"\b{re.escape(word)}\b", blob), word
    user = user_json(req)
    assert set(user) == {"change_goal", "onolys", "clinician_turns"}
    assert set(user["onolys"]) == {"counts", "instances", "globals", "summaries"}
    ids = [t["turn_id"] for t in user["clinician_turns"]]
    assert "t3" not in ids and "t4" in ids
    t4 = next(t for t in user["clinician_turns"] if t["turn_id"] == "t4")
    assert t4["preceding_client_turn"]["turn_id"] == "t3"
    assert req.temperature == 0.0 and req.unit == "tips"


@pytest.mark.parametrize("rationale", ["", "Intended code: seek_collab (synthetic)."])
async def test_prompt_uses_the_instance_quote_with_optional_rationale(transcript, result, rationale):
    run_result = result.results[0]
    uncoded, counted, *other_instances = run_result.instances
    run_result = run_result.model_copy(update={
        "instances": [uncoded, counted.model_copy(update={"rationale": rationale}), *other_instances]
    })
    _, sent = await run([good(3)], transcript, result.model_copy(update={"results": [run_result]}))

    instances = user_json(sent[0])["onolys"]["instances"]
    evidence = [i for i in instances if i["turn_id"] == "t2"]
    expected = {
        "turn_id": "t2",
        "code": "seek_collab",
        "quote": "Is it all right if we spend our time on that?",
    }
    if rationale:
        expected["rationale"] = rationale
    assert evidence == [expected]


async def test_deadline_reaches_both_attempts(transcript, result):
    sent = []

    def handler(req):
        sent.append(req)
        return {"tips": good(1)}

    state = state_for(transcript, result, FixtureClient(replies=handler))
    state.ctx.deadline = 77.0
    await tips(state, prompt="prompts/tips.md", keep=7, show=3, report="report.yaml")
    assert [r.deadline for r in sent] == [77.0, 77.0]


def validate(proposals, transcript, result):
    state = state_for(transcript, result, FixtureClient())
    turns = _clinician_turns(state)
    rules = load_report_config(FOLDER / "report.yaml").tone
    return validate_proposals(
        [Proposal(**p) for p in proposals], turns, state.ctx.protocol.data["items"], rules, 5
    )


def test_overlong_title_drops_that_tip_with_field_too_long(transcript, result):
    bad = tip()
    bad["title"] = "x " * 60  # 120 characters
    valid, violations = validate([bad, *good(3)], transcript, result)
    assert violations == [{"index": 0, "code": "field_too_long", "message": LIMITS_MESSAGE}]
    for n in ("title 80", "observation 400", "alternative 400", "why_it_matters 300", "quote text 500"):
        assert n in LIMITS_MESSAGE
    assert len(valid) == 3


async def test_retry_for_field_too_long_tells_the_model_the_limits(transcript, result):
    bad = tip()
    bad["title"] = "x " * 60
    _, sent = await run([[bad, *good(2)], good(4)], transcript, result)
    v = user_json(sent[1])["violations"]
    assert v == [{"index": 0, "code": "field_too_long", "message": LIMITS_MESSAGE}]
    text = sent[1].messages[-1].content
    assert "title 80" in text and "x x x" not in text


@pytest.mark.parametrize("field", ["observation", "why", "alt"])
async def test_overlong_body_fields_are_dropped_not_truncated(transcript, result, field):
    long = "Word. " * 200
    bad = tip(**({"observation": long} if field == "observation" else {"why": long} if field == "why" else {}))
    if field == "alt":
        bad["alternative"] = "w" * 401
    state, _ = await run([[bad, *good(3)]], transcript, result)
    assert len(state.tips.valid) == 3
    assert all(len(t.observation) <= 400 and len(t.why_it_matters) <= 300
               and len(t.alternative) <= 400 for t in state.tips.valid)


async def test_title_at_the_limit_is_kept(transcript, result):
    ok = good(3)
    ok[0]["title"] = "t" * 80
    state, _ = await run([ok], transcript, result)
    assert state.tips.valid[0].title == "t" * 80


async def test_eight_valid_proposals_keep_the_first_seven(transcript, result):
    eight = [*good(7), tip("cct", "t6", alt="Option eight in plain words.")]
    state, _ = await run([eight], transcript, result)
    assert [t.rank for t in state.tips.valid] == [1, 2, 3, 4, 5, 6, 7]
    assert len(state.tips.proposals) == 7  # the proposal cap is seven


def test_pure_validation_keeps_seven_of_eight_valid(transcript, result):
    from onolys_engine.implementation.core.runner import STEPS

    state = state_for(transcript, result, FixtureClient())
    state.tip_proposals = [*good(7), tip("cct", "t6", alt="Option eight in plain words.")]
    STEPS["tips.validate"].fn(state, keep=7, show=3, report="report.yaml")
    assert [t.rank for t in state.tips.valid] == [1, 2, 3, 4, 5, 6, 7]
    assert codes(state) == []


async def test_more_than_seven_proposals_are_capped_in_the_artifact(transcript, result):
    extras = [tip("cct", "t4", alt=f"Option {k} in plain words.") for k in range(27)]
    many = [*good(3), *extras]
    state, _ = await run([many], transcript, result)
    assert len(state.tips.proposals) == 7


@pytest.mark.parametrize("invalid", [None, "quote", "turn"])
def test_pure_validation_checks_evidence_without_a_model_call(transcript, result, invalid):
    from onolys_engine.implementation.core.runner import STEPS

    client = FixtureClient(error=AssertionError("pure validation must not call a model"))
    state = state_for(transcript, result, client)
    bad = tip(quote="words absent from the transcript") if invalid == "quote" else tip(
        turn="t3", quote="I sit at a desk all day"
    )
    state.tip_proposals = [bad, *good(3)] if invalid else good(3)
    validated = STEPS["tips.validate"].fn(state, keep=7, show=3, report="report.yaml")
    assert validated is state
    assert [t.quote.turn_id for t in state.tips.valid] == ["t4", "t6", "t9"]
    assert codes(state) == [] and len(state.tips.proposals) == (4 if invalid else 3)
    assert client.received == []


def test_pure_validation_preserves_deduplication_and_fewer_warning(transcript, result):
    from onolys_engine.implementation.core.runner import STEPS

    state = state_for(transcript, result, FixtureClient())
    state.tip_proposals = [good(1)[0], good(1)[0]]
    STEPS["tips.validate"].fn(state, keep=7, show=3, report="report.yaml")
    assert len(state.tips.valid) == 1 and codes(state) == ["fewer_tips"]
    assert len(state.tips.proposals) == 2


async def test_successful_model_tips_are_validated_once(transcript, result, monkeypatch):
    from onolys_engine.implementation.steps.report import llm_tips

    validations = []
    original = llm_tips.validate_proposals

    def validate_once(*args):
        validations.append(args[0])
        return original(*args)

    monkeypatch.setattr(llm_tips, "validate_proposals", validate_once)
    state, sent = await run([good(3)], transcript, result)
    assert len(sent) == 1 and len(state.tips.valid) == 3
    assert len(validations) == 1
