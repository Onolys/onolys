"""`llm.code_batches`: the model proposes, code locates and verifies."""

import asyncio
import json

import pytest
from helpers.builders import role_turns, turn
from helpers.demo import DEMO, demo_folder, make_state, user_json
from pydantic import ValidationError

from onolys_engine.constants import EVALUATIONS_DIR
from onolys_engine.errors import StepFailed
from onolys_engine.llm import FixtureClient, LLMBadOutput, MetricsCollector
from onolys_engine.models.volley import Volley
from onolys_engine.protocol import load_protocol
from onolys_engine.steps.llm_code import code_batches, make_response_model
from onolys_engine.steps.segment import build_volleys

pytestmark = pytest.mark.unit

TEXT = "First thing here. Second thing here."
ARGS = dict(prompt="prompts/code.md", fewshot="fewshot/code.json", batch=25, max_drop_rate=0.20)


def utt(quote, code="a", rationale="r"):
    return {"quote": quote, "code": code, "rationale": rationale}


def volleys(n):
    return [
        Volley(f"v{i + 1}", [turn(f"t{i}", text=TEXT, start_ms=i * 1000, end_ms=i * 1000 + 500)],
               {"client_turns": ["client said something"]})
        for i in range(n)
    ]


def good(req, per_volley=None):
    """A valid reply for every volley in the request: one utterance each."""
    per = per_volley or (lambda vid: [utt("First thing here.")])
    ids = [v["volley_id"] for v in user_json(req)["volleys"]]
    return req.response_model.model_validate(
        {"volleys": [{"volley_id": vid, "utterances": per(vid)} for vid in ids]}
    )


class Replies:
    """A `FixtureClient` reply function that also counts calls (1-based) for the handler."""

    def __init__(self, handler):
        self.handler, self.n = handler, 0

    def __call__(self, req):
        self.n += 1
        return self.handler(req, self.n)


def client(handler):
    return FixtureClient(replies=Replies(handler))


async def run(tmp_path, llm, vs, *, folder=None, protocol=DEMO, **over):
    state = make_state(
        folder or demo_folder(tmp_path), llm=llm, protocol=protocol, change_goal="synthetic goal",
        **{k: over.pop(k) for k in ("language",) if k in over},
        metrics=over.pop("metrics", None), deadline=over.pop("deadline", None),
    )
    state.volleys = vs
    return await code_batches(state, **{**ARGS, **over})


def batch_sizes(llm):
    return [len(user_json(r)["volleys"]) for r in llm.received]


async def test_request_shape_route_and_no_sampling_params(tmp_path):
    llm = client(lambda req, n: good(req))
    await run(tmp_path, llm, volleys(26))
    assert batch_sizes(llm) == [25, 1]
    req = llm.received[0]
    assert req.model == "mid" and req.max_tokens is None and req.temperature == 0.0
    cached = [m for m in req.messages if m.cache]
    assert len(cached) == 2 and all(m.role == "system" for m in cached)
    assert [m.role for m in req.messages][-2:] == ["system", "user"]


async def test_prompt_has_system_definitions_and_session_header(tmp_path):
    llm = client(lambda req, n: good(req))
    await run(tmp_path, llm, volleys(1), language="en")
    first, second = [m.content for m in llm.received[0].messages if m.cache]
    assert "code system" in first and "- a (A): d" in first and '    - example: "x"' in first
    assert "synthetic goal" in second and "Transcript language: en" in second
    assert "synthetic goal" not in first  # the first prefix is identical across runs


async def test_response_model_code_enum():
    model = make_response_model(["a", "b", "c"])
    ok = {"volleys": [{"volley_id": "v1", "utterances": [utt("x", "a"), utt("y", None)]}]}
    assert model.model_validate(ok)
    bad = {"volleys": [{"volley_id": "v1", "utterances": [utt("x", "zzz")]}]}
    with pytest.raises(ValidationError):
        model.model_validate(bad)


async def test_batch_size_honoured_and_instance_ids_follow_text_order(tmp_path):
    llm = client(lambda req, n: good(req))
    state = await run(tmp_path, llm, volleys(5), batch=2)
    assert batch_sizes(llm) == [2, 2, 1]
    assert [i.volley_id for i in state.instances] == ["v1", "v2", "v3", "v4", "v5"]
    assert [i.id for i in state.instances] == ["i1", "i2", "i3", "i4", "i5"]


async def test_second_batch_not_started_before_first_returns(tmp_path):
    gate = asyncio.Event()

    async def hold():
        await gate.wait()

    waiting = []

    def handler(req, n):
        return good(req)

    llm = FixtureClient(replies=Replies(handler))
    original = llm._answer

    async def gated(req, metrics):
        if not waiting:
            waiting.append(1)
            await gate.wait()
        return await original(req, metrics)

    llm._answer = gated
    task = asyncio.create_task(run(tmp_path, llm, volleys(3), batch=1))
    for _ in range(20):
        await asyncio.sleep(0)
    assert len(llm.received) == 1  # the warm call goes alone
    gate.set()
    state = await task
    assert len(llm.received) == 3 and len(state.instances) == 3


async def test_marks_the_cache_warm_after_the_first_batch(tmp_path):
    state = make_state(demo_folder(tmp_path), llm=client(lambda req, n: good(req)))
    state.volleys = volleys(2)
    state.ctx.warmed = asyncio.Event()
    await code_batches(state, **{**ARGS, "batch": 1})
    assert state.ctx.warmed.is_set()


async def test_bad_output_halves_then_retries_each_half(tmp_path):
    def handler(req, n):
        if n == 1:
            raise LLMBadOutput("truncated")
        return good(req)

    llm = client(handler)
    state = await run(tmp_path, llm, volleys(4), batch=4)
    assert batch_sizes(llm) == [4, 2, 2] and len(state.instances) == 4


async def test_bad_output_in_a_half_fails_the_run(tmp_path):
    def handler(req, n):
        if n <= 2:
            raise LLMBadOutput("truncated")
        return good(req)

    llm = client(handler)
    with pytest.raises(StepFailed):
        await run(tmp_path, llm, volleys(4), batch=4)
    assert len(llm.received) == 2  # the full batch and the first half; no third try


async def test_single_volley_bad_output_is_retried_once_then_fails(tmp_path):
    llm = client(lambda req, n: LLMBadOutput("x"))
    with pytest.raises(StepFailed):
        await run(tmp_path, llm, volleys(1))
    assert len(llm.received) == 2


async def test_drop_at_20_percent_is_kept_with_a_warning(tmp_path):
    text = "One aaa. Two bbb. Three ccc. Four ddd. Five eee."
    v = Volley("v1", [turn("t1", text=text)], {})
    quotes = ["One aaa.", "Two bbb.", "Three ccc.", "Four ddd.", "not in the transcript"]
    llm = client(lambda req, n: good(req, lambda vid: [utt(q) for q in quotes]))
    state = await run(tmp_path, llm, [v])
    assert len(llm.received) == 1  # exactly 20% is not over the limit
    assert [w.code for w in state.warnings] == ["quote_not_found"]
    assert len(state.instances) == 4


async def test_drop_over_20_percent_retries_once_then_ok(tmp_path):
    def handler(req, n):
        if n == 1:
            return good(req, lambda vid: [utt("nope one"), utt("First thing here.")])
        return good(req)

    llm = client(handler)
    state = await run(tmp_path, llm, volleys(1))
    assert len(llm.received) == 2 and state.warnings == []  # warnings of the accepted attempt only
    assert len(state.instances) == 1


async def test_drop_over_20_percent_twice_fails(tmp_path):
    llm = client(lambda req, n: good(req, lambda vid: [utt("nope"), utt("First thing here.")]))
    with pytest.raises(StepFailed):
        await run(tmp_path, llm, volleys(1))
    assert len(llm.received) == 2


async def test_located_offsets_text_and_uncoded_evidence(tmp_path):
    v = Volley("v1", [turn("t9", text="Alpha beta gamma. Delta epsilon zeta.", start_ms=10, end_ms=20)], {})
    llm = client(lambda req, n: good(req, lambda vid: [
        utt("Alpha beta gamma.", "a"), utt("delta  EPSILON zeta.", None)]))
    state = await run(tmp_path, llm, [v])
    first, second = state.instances
    assert (first.turn_id, first.start, first.end) == ("t9", 0, 17)
    assert first.quote == "Alpha beta gamma." and first.counted and first.code == "a"
    assert (first.start_ms, first.end_ms) == (10, 20)
    assert (second.start, second.end) == (18, 37)
    assert second.quote == "Delta epsilon zeta."  # the turn's text, not the model's
    assert second.code is None and second.counted is False and second.uncounted_reason == "uncoded"
    assert state.coverage["covered_words"] == state.coverage["clinician_words"] == 6
    assert state.coverage["residual_words"] == 0


async def test_overlapping_quotes_are_dropped_and_fail_the_run_past_the_rate(tmp_path):
    v = Volley("v1", [turn("t9", text="Alpha beta gamma. Delta epsilon zeta.")], {})
    llm = client(lambda req, n: good(req, lambda vid: [
        utt("Alpha beta gamma.", "a"), utt("alpha  BETA gamma.", "b"),
        utt("Delta epsilon zeta.", None), utt("Alpha beta gamma. Delta", "c")]))
    with pytest.raises(StepFailed):  # 2 of 4 dropped, twice
        await run(tmp_path, llm, [v])


async def test_quote_never_crosses_a_turn_boundary(tmp_path):
    v = Volley("v1", [turn("t1", text="Alpha beta gamma."), turn("t2", text="Delta epsilon zeta.")], {})
    llm = client(lambda req, n: good(req, lambda vid: [utt("Alpha beta gamma. Delta epsilon zeta.")]))
    with pytest.raises(StepFailed):
        await run(tmp_path, llm, [v])


async def test_second_turn_quote_is_located_in_its_own_turn(tmp_path):
    v = Volley("v1", [turn("t1", text="Alpha beta gamma."), turn("t2", text="Delta epsilon zeta.")], {})
    llm = client(lambda req, n: good(req, lambda vid: [utt("Alpha beta gamma."), utt("Delta epsilon zeta.", "b")]))
    state = await run(tmp_path, llm, [v])
    assert [(i.turn_id, i.start, i.end) for i in state.instances] == [("t1", 0, 17), ("t2", 0, 19)]


async def test_metrics_and_deadline_reach_every_request(tmp_path):
    m = MetricsCollector()
    llm = client(lambda req, n: good(req))
    await run(tmp_path, llm, volleys(26), metrics=m, deadline=123.5)
    assert [r.deadline for r in llm.received] == [123.5, 123.5]
    assert m.snapshot()["calls"] == 2
    assert {r["unit"] for r in m.records} == {"v1-v25", "v26-v26"}


def resp(req, ids):
    return req.response_model.model_validate(
        {"volleys": [{"volley_id": v, "utterances": [utt("First thing here.")]} for v in ids]}
    )


@pytest.mark.parametrize(
    "ids",
    [[], ["v1", "v3"], ["v1", "v2", "v2", "v3"], ["v1", "v2", "v3", "vX"], ["v1", "v2", "vX"]],
    ids=["empty_outer", "omitted_middle", "duplicate", "unknown_extra", "unknown_replaces"],
)
async def test_incomplete_volley_coverage_fails_the_run(tmp_path, ids):
    llm = client(lambda req, n: resp(req, ids))
    with pytest.raises(StepFailed):
        await run(tmp_path, llm, volleys(3))


async def test_incomplete_coverage_recovers_via_halving(tmp_path):
    def handler(req, n):
        return resp(req, [] if n == 1 else [v["volley_id"] for v in user_json(req)["volleys"]])

    llm = client(handler)
    state = await run(tmp_path, llm, volleys(2))
    assert batch_sizes(llm) == [2, 1, 1] and len(state.instances) == 2


async def test_an_explicit_empty_utterance_list_is_valid(tmp_path):
    def handler(req, n):
        return req.response_model.model_validate({"volleys": [
            {"volley_id": "v1", "utterances": [utt("First thing here.")]},
            {"volley_id": "v2", "utterances": []},
        ]})

    state = await run(tmp_path, client(handler), volleys(2))
    assert [i.volley_id for i in state.instances] == ["v1"]


def context_volleys(spec):
    return build_volleys(role_turns(spec), 3, 6, ["question"])


@pytest.mark.parametrize("client_texts,expected", [
    ([f"client reply number {i}" for i in range(6)], [f"client reply number {i}" for i in range(2, 6)]),
    (["old " * 70, "middle " * 80, "recent " * 71], ["recent " * 71]),
    (["旧" * 160, "新" * 150], ["新" * 150]),
])
async def test_client_context_is_bounded_text_without_ids(tmp_path, client_texts, expected):
    vs = context_volleys([*(("B", t) for t in client_texts), ("A", TEXT)])
    llm = client(lambda req, n: good(req))
    await run(tmp_path, llm, vs)
    rendered = user_json(llm.received[0])["volleys"][0]
    assert rendered["context_before"] == {"client_turns": expected, "previous_clinician_volley": None}
    assert "private-id" not in json.dumps(rendered["context_before"])
    prefixes = [m.content for m in llm.received[0].messages if m.cache]
    assert all(t not in p for t in expected for p in prefixes)


async def test_previous_volley_crosses_batches_and_batches_stay_disjoint(tmp_path):
    previous = " ".join(f"word{i}" for i in range(125))
    vs = context_volleys([("A", previous), ("B", "yeah"), ("A", "Last statement?"),
                          ("B", "sure"), ("A", TEXT)])
    llm = client(lambda req, n: good(req, lambda vid: [utt(
        user_json(req)["volleys"][0]["clinician_turns"][0]["text"])]))
    await run(tmp_path, llm, vs, batch=1)
    assert len(llm.received) == 2
    context = user_json(llm.received[1])["volleys"][0]["context_before"]
    expected = " ".join((previous + " Last statement?").split()[-100:])
    assert context == {"client_turns": ["yeah", "sure"], "previous_clinician_volley": expected}
    first = [m.content for m in llm.received[0].messages if m.cache]
    second = [m.content for m in llm.received[1].messages if m.cache]
    assert first == second  # byte-identical prefixes, so the cache is shared
    ids = [{t["turn_id"] for v in user_json(r)["volleys"] for t in v["clinician_turns"]}
           for r in llm.received]
    assert ids[0].isdisjoint(ids[1])


@pytest.mark.parametrize("source", ["client", "clinician"])
async def test_context_only_quote_is_dropped_without_a_retry(tmp_path, source):
    text = "Permission was already granted."
    spec = [("B", text), ("A", TEXT)] if source == "client" else [
        ("A", text + "?"), ("B", "yes"), ("A", TEXT)]
    vs = context_volleys(spec)
    llm = client(lambda req, n: good(req, lambda vid: [utt(text)] if vid == vs[-1].id else []))
    state = await run(tmp_path, llm, vs, batch=1)
    assert len(llm.received) == len(vs)
    assert state.instances == [] and [w.code for w in state.warnings] == ["context_quote"]


@pytest.mark.parametrize(("batch", "expected"), [(1, "context_quote"), (2, "quote_not_found")])
async def test_context_quote_requires_absence_from_the_actual_batch(tmp_path, batch, expected):
    previous = "Permission was already granted."
    current = ["One aaa.", "Two bbb.", "Three ccc.", "Four ddd."]
    vs = context_volleys([("A", previous), ("B", "A substantive client response."),
                          ("A", " ".join(current))])
    llm = client(lambda req, n: good(req, lambda vid: [
        *(utt(t) for t in current), utt(previous)] if vid == vs[-1].id else []))
    state = await run(tmp_path, llm, vs, batch=batch)
    assert len(llm.received) == (2 if batch == 1 else 1)
    assert [w.code for w in state.warnings] == [expected]
    assert [i.quote for i in state.instances] == current


async def test_same_batch_context_quote_counts_toward_the_retry_rate(tmp_path):
    previous = "Permission was already granted."
    vs = context_volleys([("A", previous), ("B", "A substantive client response."), ("A", TEXT)])
    llm = client(lambda req, n: good(req, lambda vid: [utt(previous)] if vid == vs[-1].id else []))
    with pytest.raises(StepFailed):
        await run(tmp_path, llm, vs)
    assert len(llm.received) == 2


async def test_current_quote_wins_over_context_but_overlap_still_fails(tmp_path):
    vs = context_volleys([("B", TEXT), ("A", TEXT)])
    llm = client(lambda req, n: good(req))
    state = await run(tmp_path, llm, vs)
    assert len(llm.received) == 1 and len(state.instances) == 1 and state.warnings == []
    llm = client(lambda req, n: good(req, lambda vid: [utt("First thing here.")] * 2))
    with pytest.raises(StepFailed):
        await run(tmp_path, llm, vs)
    assert len(llm.received) == 2


async def test_context_quotes_do_not_dilute_actual_quote_misses(tmp_path):
    vs = context_volleys([("B", "A context sentence."), ("A", TEXT)])

    def handler(req, n):
        if n == 1:
            return good(req, lambda vid: [utt("A context sentence.")] * 8 + [
                utt("First thing here."), utt("An invented sentence.")])
        return good(req)

    llm = client(handler)
    state = await run(tmp_path, llm, vs)
    assert len(llm.received) == 2 and len(state.instances) == 1 and state.warnings == []


async def test_other_volleys_quote_without_own_context_is_a_real_miss(tmp_path):
    vs = volleys(2)
    vs[0] = Volley("v1", [turn("t0", text="Different current evidence.")], {})
    llm = client(lambda req, n: good(req))
    with pytest.raises(StepFailed):
        await run(tmp_path, llm, vs)
    assert len(llm.received) == 2


async def test_coverage_gap_threshold_no_retry_and_uncoded_is_located(tmp_path):
    vs = [Volley(f"v{i}", [turn(f"t{i}", text="word " * words)])
          for i, words in enumerate([39, 40, 40], 1)]
    llm = client(lambda req, n: good(req, lambda vid: [utt("word", None)] if vid == "v3" else []))
    state = await run(tmp_path, llm, vs, batch=1)
    assert len(llm.received) == 3
    assert [(w.code, w.severity) for w in state.warnings] == [("coverage_gap", "info")]
    assert "v2" in state.warnings[0].detail
    assert state.coverage["clinician_words"] == 119 and state.coverage["covered_words"] == 1
    assert [v["residual_words"] for v in state.coverage["volleys"]] == [39, 40, 39]


async def test_coverage_uses_only_the_accepted_attempt_and_all_clinician_turns(tmp_path):
    v = Volley("v1", [turn("t1", text="one two"), turn("t2", text="three " * 38)],
               {"client_turns": ["client " * 100]})
    llm = client(lambda req, n: good(req, lambda vid: [utt("one two"), utt("invented text")] if n == 1 else []))
    state = await run(tmp_path, llm, [v])
    assert len(llm.received) == 2 and state.instances == []
    assert [(w.code, w.severity) for w in state.warnings] == [("coverage_gap", "info")]
    assert state.coverage["clinician_words"] == state.coverage["residual_words"] == 40


async def test_no_volleys_means_no_calls_and_zero_coverage(tmp_path):
    llm = client(lambda req, n: good(req))
    state = await run(tmp_path, llm, [])
    assert llm.received == [] and state.warnings == []
    assert state.coverage == {"clinician_words": 0, "covered_words": 0, "residual_words": 0, "volleys": []}


async def test_context_only_gap_stays_info_without_retry(tmp_path):
    v = Volley("v1", [turn("t1", text="word " * 40)], {"client_turns": ["A context sentence."]})
    llm = client(lambda req, n: good(req, lambda vid: [utt("A context sentence.")]))
    state = await run(tmp_path, llm, [v])
    assert len(llm.received) == 1
    assert [(w.code, w.severity) for w in state.warnings] == [
        ("context_quote", "warning"), ("coverage_gap", "info")]


async def test_overlong_rationale_is_truncated_with_an_info_warning(tmp_path):
    llm = client(lambda req, n: good(req, lambda vid: [utt("First thing here.", "a", "word " * 100)]))
    state = await run(tmp_path, llm, volleys(1))
    (inst,) = state.instances
    assert len(inst.rationale) <= 300 and inst.rationale.endswith("…")
    (w,) = [w for w in state.warnings if w.code == "text_truncated"]
    assert w.severity == "info" and "rationale" in w.detail
    assert inst.code == "a" and inst.counted


async def test_rationale_at_the_limit_is_untouched(tmp_path):
    llm = client(lambda req, n: good(req, lambda vid: [utt("First thing here.", "a", "r" * 300)]))
    state = await run(tmp_path, llm, volleys(1))
    assert state.instances[0].rationale == "r" * 300
    assert not [w for w in state.warnings if w.code == "text_truncated"]


def test_miti_prompt_renders_codes_examples_and_fewshot_context():
    folder = EVALUATIONS_DIR / "miti"
    protocol = load_protocol("miti-4.2.1")
    state = make_state(folder, protocol=protocol, change_goal="g")
    from onolys_engine.steps.llm_code import _prompt

    prompt = _prompt(state, "prompts/code.md", "fewshot/code.json")
    first = prompt.prefixes[0]
    assert "### Example 1" in first and '"volleys"' in first
    assert "synthetic" not in first  # example markers are not sent to the model
    for item in protocol.data["items"]:
        if item["kind"] == "count":
            assert f"- {item['id']} (" in first
    assert "cr" in str(prompt.response_model.model_json_schema())
    examples = json.loads(protocol.data["fewshot"]["fewshot/code.json"])
    assert all("context_before" in ex["input"] for ex in examples)
    assert "previous_other_turn" not in protocol.data["fewshot"]["fewshot/code.json"]
