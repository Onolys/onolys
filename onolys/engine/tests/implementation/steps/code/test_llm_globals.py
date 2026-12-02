"""`llm.rate_globals` and `globals.cap`: the model rates, code locates and caps."""

import pytest
from helpers.builders import turn
from helpers.demo import DEMO, demo_folder, make_state, user_json
from pydantic import ValidationError

from onolys_engine.implementation.core.protocol import load_protocol
from onolys_engine.implementation.core.state import RoleTurn
from onolys_engine.implementation.llm import FixtureClient, LLMBadOutput, MetricsCollector
from onolys_engine.implementation.steps.code.llm_globals import rate_globals
from onolys_engine.implementation.steps.common.replies import make_globals_response_model
from onolys_engine.implementation.steps.score.score import cap
from onolys_engine.implementation.utils.constants import SHARED_DIR
from onolys_engine.implementation.utils.errors import StepFailed

pytestmark = pytest.mark.unit

T1 = "You want to walk more. What would help?"
T2 = "I would have more energy."
T3 = "You decide what fits your week."
GOOD = [{"turn_id": "t1", "quote": "What would help?"}, {"turn_id": "t3", "quote": "You decide what fits"}]
ARGS = dict(prompt="prompts/globals.md", fewshot="fewshot/globals.json")


def ev(turn_id, quote):
    return {"turn_id": turn_id, "quote": quote}


def g(score, evidence, poor=None, reason="r"):
    return {"score": score, "reason": reason, "evidence": evidence, "poor_practice_cited": poor or []}


def reply(req, globals_):
    return req.response_model.model_validate({"globals": globals_})


def client(globals_):
    return FixtureClient(replies=lambda req: reply(req, globals_))


async def run(tmp_path, llm, protocol=DEMO, folder=None, **over):
    state = make_state(folder or demo_folder(tmp_path), llm=llm, protocol=protocol,
                       change_goal="walk more", **over)
    state.turns = [
        RoleTurn(turn("t1", "A", T1, start_ms=0, end_ms=1000), "subject"),
        RoleTurn(turn("t2", "B", T2, start_ms=1000, end_ms=2000), "other"),
        RoleTurn(turn("t3", "A", T3, start_ms=2000, end_ms=3000), "subject"),
    ]
    return await rate_globals(state, **ARGS)


async def test_no_evidence_keeps_the_model_score_and_only_informs(tmp_path):
    state = await run(tmp_path, client({"g1": g(5, []), "g2": g(4, [])}))
    g1 = state.scores["g1"]
    assert (g1.score, g1.source, g1.raw_score) == (5, "model", 5) and g1.evidence == []
    assert any(w.code == "insufficient_evidence" and w.item_id == "g1" for w in state.warnings)
    assert state.scores["g2"].score == 4 and state.scores["g2"].source == "model"
    assert all(w.severity == "info" for w in state.warnings)
    assert all("reset" not in w.detail for w in state.warnings)


async def test_evidence_is_located_and_kept(tmp_path):
    state = await run(tmp_path, client({"g1": g(4, GOOD), "g2": g(2, [ev("t2", "more energy")])}))
    g1 = state.scores["g1"]
    assert (g1.score, g1.source, g1.raw_score) == (4, "model", 4)
    e = g1.evidence[0]
    assert (e.turn_id, e.quote) == ("t1", "What would help?") and T1[e.start : e.end] == e.quote
    assert state.scores["g2"].score == 2 and state.warnings == []


async def test_unlocatable_quote_is_dropped_then_evidence_is_insufficient(tmp_path):
    bad = [ev("t1", "What would help?"), ev("t3", "totally invented sentence xyz qqq")]
    state = await run(tmp_path, client({"g1": g(4, bad), "g2": g(4, [ev("t1", "What would help?")])}))
    codes = [(w.code, w.item_id) for w in state.warnings]
    assert ("quote_not_found", "g1") in codes and ("insufficient_evidence", "g1") in codes
    assert (state.scores["g1"].score, state.scores["g1"].source) == (4, "model")
    assert len(state.scores["g1"].evidence) == 1
    assert next(w for w in state.warnings if w.code == "insufficient_evidence").severity == "info"


async def test_poor_practice_is_recorded_per_item(tmp_path):
    poor = [ev("t1", "What would help?")]
    state = await run(tmp_path, client({"g1": g(5, GOOD, poor), "g2": g(5, GOOD)}))
    assert state.poor_practice == {"g1": True, "g2": False}


async def test_cap_applies_only_to_an_item_with_caps_when_poor_practice_is_cited(tmp_path):
    poor = [ev("t1", "What would help?")]
    state = await run(tmp_path, client({"g1": g(5, GOOD, poor), "g2": g(5, GOOD, poor)}))
    state = cap(state)  # g1 has caps (max 3), g2 has none
    g1, g2 = state.scores["g1"], state.scores["g2"]
    assert (g1.score, g1.source, g1.raw_score) == (3, "capped", 5)
    assert any(w.code == "capped" and w.item_id == "g1" for w in state.warnings)
    assert (g2.score, g2.source, g2.raw_score) == (5, "model", 5)
    assert not any(w.code == "capped" and w.item_id == "g2" for w in state.warnings)


async def test_no_cap_without_poor_practice_or_at_or_below_the_cap(tmp_path):
    state = cap(await run(tmp_path, client({"g1": g(5, GOOD), "g2": g(5, GOOD)})))
    assert state.scores["g1"].source == "model"
    state = cap(await run(tmp_path, client({"g1": g(2, GOOD, [ev("t1", "x")]), "g2": g(2, GOOD)})))
    assert (state.scores["g1"].score, state.scores["g1"].source) == (2, "model")


async def test_sparse_evidence_still_applies_the_poor_practice_cap(tmp_path):
    state = await run(tmp_path, client({
        "g1": g(5, [], [ev("t1", "What would help?")]), "g2": g(5, [])}))
    state = cap(state)
    g1 = state.scores["g1"]
    assert (g1.score, g1.source, g1.raw_score) == (3, "capped", 5)
    assert state.scores["g2"].score == 5
    assert {w.code for w in state.warnings} == {"insufficient_evidence", "capped"}
    assert all(w.severity == "info" for w in state.warnings)


@pytest.mark.parametrize("bad", [0, 6, -1])
async def test_an_out_of_scale_score_fails_the_run(tmp_path, bad):
    with pytest.raises(StepFailed, match="g1") as err:
        await run(tmp_path, client({"g1": g(bad, GOOD), "g2": g(3, GOOD)}))
    assert err.value.code == "run_failed"


async def test_invalid_model_output_fails_the_run(tmp_path):
    llm = FixtureClient(error=LLMBadOutput("truncated"))
    with pytest.raises(StepFailed) as err:
        await run(tmp_path, llm)
    # the whole call is made twice; the client's own retries are inside each call
    assert err.value.code == "run_failed" and len(llm.received) == 2


async def test_bad_output_once_is_asked_for_again_and_then_succeeds(tmp_path):
    good = {"g1": g(4, GOOD), "g2": g(2, [ev("t2", "more energy")])}
    seen = []

    def replies(req):
        seen.append(req.unit)
        return LLMBadOutput("bad") if len(seen) == 1 else reply(req, good)

    state = await run(tmp_path, FixtureClient(replies=replies))
    assert seen == ["globals", "globals-retry"] and state.scores["g1"].score == 4


async def test_request_shape_route_and_no_counts(tmp_path):
    llm = client({"g1": g(4, GOOD), "g2": g(4, GOOD)})
    await run(tmp_path, llm)
    req = llm.received[0]
    assert req.model == "mid" and req.max_tokens is None and req.unit == "globals"
    user = user_json(req)
    assert user["change_goal"] == "walk more"
    assert [t["turn_id"] for t in user["turns"]] == ["t1", "t2", "t3"]
    assert [t["speaker"] for t in user["turns"]] == ["clinician", "client", "clinician"]
    text = req.messages[-1].content.lower()
    assert "count" not in text and "tally" not in text
    prefix = "\n".join(m.content for m in req.messages if m.cache)
    assert "globals system" in prefix and "Global one" in prefix and "g2" in prefix


async def test_deadline_and_metrics_reach_the_request(tmp_path):
    m = MetricsCollector()
    llm = client({"g1": g(4, GOOD), "g2": g(4, GOOD)})
    await run(tmp_path, llm, metrics=m, deadline=42.0)
    assert [r.deadline for r in llm.received] == [42.0] and m.snapshot()["calls"] == 1


def test_response_model_requires_every_global():
    model = make_globals_response_model(["g1", "g2"])
    with pytest.raises(ValidationError):
        model.model_validate({"globals": {"g1": g(3, [])}})


@pytest.mark.parametrize("score", [1, 2, 4, 5])
async def test_one_located_quote_preserves_score_and_evidence(tmp_path, score):
    state = await run(tmp_path, client({"g1": g(score, GOOD[:1]), "g2": g(4, GOOD)}))
    rating = state.scores["g1"]
    assert (rating.score, rating.source, rating.raw_score) == (score, "model", score)
    assert len(rating.evidence) == 1 and rating.evidence[0].quote == "What would help?"
    (warning,) = state.warnings
    assert (warning.code, warning.severity, warning.item_id) == ("insufficient_evidence", "info", "g1")


async def test_overlong_reason_is_truncated_and_cited_lists_are_capped(tmp_path):
    many = [ev("t1", "What would help?")] * 25
    state = await run(tmp_path, client({"g1": g(4, many, reason="word " * 200), "g2": g(2, [])}))
    g1 = state.scores["g1"]
    assert len(g1.reason) <= 300 and g1.reason.endswith("…") and len(g1.evidence) == 10
    (w,) = [w for w in state.warnings if w.code == "text_truncated"]
    assert w.item_id == "g1" and "reason" in w.detail and "quote lists" in w.detail


async def test_protocol_without_globals_rates_nothing(tmp_path):
    protocol = DEMO.model_copy(update={"data": {**DEMO.data, "items": [
        i for i in DEMO.data["items"] if i["kind"] == "count"]}})
    llm = client({})
    state = await run(tmp_path, llm, protocol=protocol)
    assert state.scores == {} and llm.received == []


async def test_miti_sst_five_without_evidence_and_all_four_globals():
    protocol = load_protocol("miti-4.2.1")
    ids = ("cct", "sst", "partnership", "empathy")
    llm = client({i: g(5 if i == "sst" else 3, []) for i in ids})
    state = make_state(SHARED_DIR, llm=llm, protocol=protocol, change_goal="walk more")
    state.turns = [RoleTurn(turn("t1", "A", T1), "subject")]
    state = await rate_globals(state, prompt="prompts/globals.md", fewshot="fewshot/globals.json")
    assert set(state.scores) == set(ids)
    assert (state.scores["sst"].score, state.scores["sst"].source) == (5, "model")
    assert state.scores["sst"].evidence == []
    assert all(w.severity == "info" for w in state.warnings)
