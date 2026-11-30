"""`llm.code_batches`: the model proposes, code locates and verifies."""

import asyncio
import json
from dataclasses import replace

import pytest
import yaml
from helpers.builders import role_turns, turn
from helpers.demo import DEMO, demo_folder, make_state, user_json
from pydantic import ValidationError

from onolys_engine.combos import Combo
from onolys_engine.engine import Engine
from onolys_engine.errors import ConfigError, StepFailed
from onolys_engine.llm import FixtureClient, LLMBadOutput, MetricsCollector
from onolys_engine.loader import load_pipeline
from onolys_engine.state import Part, RoleTurn, Volley
from onolys_engine.steps import llm_code
from onolys_engine.steps.llm_code import code_batches
from onolys_engine.steps.replies import make_code_response_model, make_part_response_model
from onolys_engine.steps.segment import SegmentParams, build_volleys

pytestmark = pytest.mark.unit

TEXT = "First thing here. Second thing here."
ARGS = dict(
    prompt="prompts/code.md", fewshot="fewshot/code.json", batch={"volleys": 25},
    context_turns=6, max_drop_rate=0.20,
)


def utt(quote, code="a", rationale="r"):
    return {"quote": quote, "code": code, "rationale": rationale}


def volleys(n):
    return [
        Volley(f"v{i + 1}", [turn(f"t{i}", text=TEXT, start_ms=i * 1000, end_ms=i * 1000 + 500)])
        for i in range(n)
    ]


def good(req, per_volley=None):
    """A valid reply for every volley in the request: one utterance each."""
    per = per_volley or (lambda vid: [utt("First thing here.")])
    ids = list(dict.fromkeys(t["volley_id"] for t in user_json(req)["turns"] if "volley_id" in t))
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
    state.turns = over.pop("turns", [RoleTurn(t, "subject") for v in vs for t in v.turns])
    return await code_batches(state, **{**ARGS, **over})


def batch_sizes(llm):
    return [len({t["volley_id"] for t in user_json(r)["turns"] if "volley_id" in t}) for r in llm.received]


@pytest.mark.parametrize(
    ("batch", "expected"),
    [
        ({"volleys": 25}, ("volleys", 25)),
        ({"volleys": "all"}, ("volleys", "all")),
        ({"parts": 1}, ("parts", 1)),
    ],
)
def test_batch_mapping_preserves_the_unit_and_limit(batch, expected):
    assert llm_code._parse_batch(batch) == expected


@pytest.mark.parametrize(
    "batch",
    [
        25, "all", None, [], {}, {"volleys": 25, "parts": 1}, {"unknown": 1},
        {"volleys": 0}, {"parts": -1}, {"volleys": True}, {"parts": True},
        {"volleys": 2.0}, {"parts": "1"}, {"parts": "all"},
    ],
)
async def test_invalid_batch_setting_fails_before_sending_a_request(tmp_path, batch):
    llm = client(lambda req, n: good(req))
    with pytest.raises(ConfigError, match=r"llm\.code_batches batch"):
        await run(tmp_path, llm, volleys(1), batch=batch)
    assert llm.received == []


async def test_all_volleys_are_sent_in_a_single_request(tmp_path):
    llm = client(lambda req, n: good(req))
    await run(tmp_path, llm, volleys(26), batch={"volleys": "all"})
    assert batch_sizes(llm) == [26]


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
    model = make_code_response_model(["a", "b", "c"])
    ok = {"volleys": [{"volley_id": "v1", "utterances": [utt("x", "a"), utt("y", None)]}]}
    assert model.model_validate(ok)
    bad = {"volleys": [{"volley_id": "v1", "utterances": [utt("x", "zzz")]}]}
    with pytest.raises(ValidationError):
        model.model_validate(bad)


async def test_batch_size_honoured_and_instance_ids_follow_text_order(tmp_path):
    llm = client(lambda req, n: good(req))
    state = await run(tmp_path, llm, volleys(5), batch={"volleys": 2})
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
    task = asyncio.create_task(run(tmp_path, llm, volleys(3), batch={"volleys": 1}))
    for _ in range(20):
        await asyncio.sleep(0)
    assert len(llm.received) == 1  # the warm call goes alone
    gate.set()
    state = await task
    assert len(llm.received) == 3 and len(state.instances) == 3


async def test_marks_the_cache_warm_after_the_first_batch(tmp_path):
    state = make_state(demo_folder(tmp_path), llm=client(lambda req, n: good(req)))
    state.volleys = volleys(2)
    state.turns = [RoleTurn(t, "subject") for v in state.volleys for t in v.turns]
    state.ctx.warmed = asyncio.Event()
    await code_batches(state, **{**ARGS, "batch": {"volleys": 1}})
    assert state.ctx.warmed.is_set()


async def test_bad_output_halves_then_retries_each_half(tmp_path):
    def handler(req, n):
        if n == 1:
            raise LLMBadOutput("truncated")
        return good(req)

    llm = client(handler)
    state = await run(tmp_path, llm, volleys(4), batch={"volleys": 4})
    assert batch_sizes(llm) == [4, 2, 2] and len(state.instances) == 4


async def test_bad_output_in_a_half_fails_the_run(tmp_path):
    def handler(req, n):
        if n <= 2:
            raise LLMBadOutput("truncated")
        return good(req)

    llm = client(handler)
    with pytest.raises(StepFailed):
        await run(tmp_path, llm, volleys(4), batch={"volleys": 4})
    assert len(llm.received) == 2  # the full batch and the first half; no third try


async def test_single_volley_bad_output_is_retried_once_then_fails(tmp_path):
    llm = client(lambda req, n: LLMBadOutput("x"))
    with pytest.raises(StepFailed):
        await run(tmp_path, llm, volleys(1))
    assert len(llm.received) == 2


async def test_drop_at_20_percent_is_kept_with_a_warning(tmp_path):
    text = "One aaa. Two bbb. Three ccc. Four ddd. Five eee."
    v = Volley("v1", [turn("t1", text=text)])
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
    assert user_json(llm.received[0]) == user_json(llm.received[1])
    assert len(state.instances) == 1


async def test_drop_over_20_percent_twice_fails(tmp_path):
    llm = client(lambda req, n: good(req, lambda vid: [utt("nope"), utt("First thing here.")]))
    with pytest.raises(StepFailed):
        await run(tmp_path, llm, volleys(1))
    assert len(llm.received) == 2


async def test_located_offsets_text_and_uncoded_evidence(tmp_path):
    v = Volley("v1", [turn("t9", text="Alpha beta gamma. Delta epsilon zeta.", start_ms=10, end_ms=20)])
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
    v = Volley("v1", [turn("t9", text="Alpha beta gamma. Delta epsilon zeta.")])
    llm = client(lambda req, n: good(req, lambda vid: [
        utt("Alpha beta gamma.", "a"), utt("alpha  BETA gamma.", "b"),
        utt("Delta epsilon zeta.", None), utt("Alpha beta gamma. Delta", "c")]))
    with pytest.raises(StepFailed):  # 2 of 4 dropped, twice
        await run(tmp_path, llm, [v])


async def test_quote_never_crosses_a_turn_boundary(tmp_path):
    v = Volley("v1", [turn("t1", text="Alpha beta gamma."), turn("t2", text="Delta epsilon zeta.")])
    llm = client(lambda req, n: good(req, lambda vid: [utt("Alpha beta gamma. Delta epsilon zeta.")]))
    with pytest.raises(StepFailed):
        await run(tmp_path, llm, [v])


async def test_second_turn_quote_is_located_in_its_own_turn(tmp_path):
    v = Volley("v1", [turn("t1", text="Alpha beta gamma."), turn("t2", text="Delta epsilon zeta.")])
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
        return resp(req, [] if n == 1 else list(dict.fromkeys(t["volley_id"] for t in user_json(req)["turns"] if "volley_id" in t)))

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
    turns = role_turns(spec)
    vs = build_volleys(turns, SegmentParams(3, 6, ["question"]))
    return vs, turns


@pytest.mark.parametrize("prefix_count", [0, 2, 8])
async def test_batch_context_and_turns_are_ordered_uncapped_and_have_no_turn_ids(tmp_path, prefix_count):
    spec = [("A" if i % 2 else "B", f"Earlier {i} " + "long " * 180) for i in range(prefix_count)]
    spec += [("A", "A question?"), ("B", "yes"), ("A", TEXT), ("B", "yeah"),
             ("A", "More evidence."), ("B", "Excluded trailing reply.")]
    turns = role_turns(spec)
    vs = build_volleys(turns, SegmentParams(3, 6, ["question"]))
    llm = client(lambda req, n: good(req, lambda vid: []))
    await run(tmp_path, llm, vs, batch={"volleys": 1}, turns=turns)
    payload = user_json(llm.received[-1])
    assert payload == {
        "context": [{"speaker": "clinician" if t.role == "subject" else "client", "text": t.turn.text}
                    for t in turns[max(0, prefix_count - 4):prefix_count + 2]],
        "turns": [{"speaker": "clinician", "text": TEXT, "volley_id": vs[-1].id},
                  {"speaker": "client", "text": "yeah"},
                  {"speaker": "clinician", "text": "More evidence.", "volley_id": vs[-1].id}],
    }
    assert all("long " * 180 in t["text"] for t in payload["context"] if t["text"].startswith("Earlier"))


async def test_context_uses_only_selected_span_and_halves_get_their_own_context(tmp_path):
    from onolys_engine.scoring.result import CodedSpan
    from onolys_engine.steps.prepare import select_span

    spec = [("B", "Outside selected span."), ("A", "Outside clinician?")]
    spec += [("B", "Selected first client."), ("A", "Selected question?"),
             ("B", "yes"), ("A", TEXT), ("B", "Outside end.")]
    turns = role_turns(spec)
    state = make_state(demo_folder(tmp_path))
    state.turns = turns
    state.transcript = state.transcript.model_copy(update={"turns": [rt.turn for rt in turns]})
    state.request = state.request.model_copy(update={"coded_span": CodedSpan(start_turn=2, end_turn=6)})
    state = select_span(state)
    vs = build_volleys(state.turns, SegmentParams(3, 6, ["question"]))
    llm = client(lambda req, n: LLMBadOutput("halve") if n == 1 else good(req, lambda vid: []))
    await run(tmp_path, llm, vs, turns=state.turns, context_turns=6)
    assert batch_sizes(llm) == [2, 1, 1]
    assert user_json(llm.received[1])["context"] == [{"speaker": "client", "text": "Selected first client."}]
    assert user_json(llm.received[2])["context"] == [
        {"speaker": "client", "text": "Selected first client."},
        {"speaker": "clinician", "text": "Selected question?"},
        {"speaker": "client", "text": "yes"},
    ]
    assert all("Outside" not in json.dumps(user_json(r)) for r in llm.received)


@pytest.mark.parametrize("source", ["client", "clinician"])
async def test_context_only_quote_is_dropped_without_a_retry(tmp_path, source):
    text = "Permission was already granted."
    spec = [("B", text), ("A", TEXT)] if source == "client" else [
        ("A", text + "?"), ("B", "yes"), ("A", TEXT)]
    vs, turns = context_volleys(spec)
    llm = client(lambda req, n: good(req, lambda vid: [utt(text)] if vid == vs[-1].id else []))
    state = await run(tmp_path, llm, vs, turns=turns, batch={"volleys": 1})
    assert len(llm.received) == len(vs)
    assert state.instances == [] and [w.code for w in state.warnings] == ["context_quote"]


@pytest.mark.parametrize(("batch", "expected"), [(1, "context_quote"), (2, "quote_not_found")])
async def test_context_quote_requires_absence_from_the_actual_batch(tmp_path, batch, expected):
    previous = "Permission was already granted."
    current = ["One aaa.", "Two bbb.", "Three ccc.", "Four ddd."]
    vs, turns = context_volleys([("A", previous), ("B", "A substantive client response."),
                          ("A", " ".join(current))])
    llm = client(lambda req, n: good(req, lambda vid: [
        *(utt(t) for t in current), utt(previous)] if vid == vs[-1].id else []))
    state = await run(tmp_path, llm, vs, turns=turns, batch={"volleys": batch})
    assert len(llm.received) == (2 if batch == 1 else 1)
    assert [w.code for w in state.warnings] == [expected]
    assert [i.quote for i in state.instances] == current


async def test_same_batch_context_quote_counts_toward_the_retry_rate(tmp_path):
    previous = "Permission was already granted."
    vs, turns = context_volleys([("A", previous), ("B", "A substantive client response."), ("A", TEXT)])
    llm = client(lambda req, n: good(req, lambda vid: [utt(previous)] if vid == vs[-1].id else []))
    with pytest.raises(StepFailed):
        await run(tmp_path, llm, vs, turns=turns)
    assert len(llm.received) == 2


async def test_current_quote_wins_over_context_but_overlap_still_fails(tmp_path):
    vs, turns = context_volleys([("B", TEXT), ("A", TEXT)])
    llm = client(lambda req, n: good(req))
    state = await run(tmp_path, llm, vs, turns=turns)
    assert len(llm.received) == 1 and len(state.instances) == 1 and state.warnings == []
    llm = client(lambda req, n: good(req, lambda vid: [utt("First thing here.")] * 2))
    with pytest.raises(StepFailed):
        await run(tmp_path, llm, vs, turns=turns)
    assert len(llm.received) == 2


async def test_context_quotes_do_not_dilute_actual_quote_misses(tmp_path):
    vs, turns = context_volleys([("B", "A context sentence."), ("A", TEXT)])

    def handler(req, n):
        if n == 1:
            return good(req, lambda vid: [utt("A context sentence.")] * 8 + [
                utt("First thing here."), utt("An invented sentence.")])
        return good(req)

    llm = client(handler)
    state = await run(tmp_path, llm, vs, turns=turns)
    assert len(llm.received) == 2 and len(state.instances) == 1 and state.warnings == []


async def test_other_volleys_quote_without_own_context_is_a_real_miss(tmp_path):
    vs = volleys(2)
    vs[0] = Volley("v1", [turn("t0", text="Different current evidence.")])
    llm = client(lambda req, n: good(req))
    with pytest.raises(StepFailed):
        await run(tmp_path, llm, vs)
    assert len(llm.received) == 2


async def test_coverage_gap_threshold_no_retry_and_uncoded_is_located(tmp_path):
    vs = [Volley(f"v{i}", [turn(f"t{i}", text="word " * words)])
          for i, words in enumerate([39, 40, 40], 1)]
    llm = client(lambda req, n: good(req, lambda vid: [utt("word", None)] if vid == "v3" else []))
    state = await run(tmp_path, llm, vs, batch={"volleys": 1})
    assert len(llm.received) == 3
    assert [(w.code, w.severity) for w in state.warnings] == [("coverage_gap", "info")]
    assert "v2" in state.warnings[0].detail
    assert state.coverage["clinician_words"] == 119 and state.coverage["covered_words"] == 1
    assert [v["residual_words"] for v in state.coverage["volleys"]] == [39, 40, 39]


async def test_coverage_uses_only_the_accepted_attempt_and_all_clinician_turns(tmp_path):
    v = Volley("v1", [turn("t1", text="one two"), turn("t2", text="three " * 38)])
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
    vs, turns = context_volleys([("B", "A context sentence."), ("A", "word " * 40)])
    llm = client(lambda req, n: good(req, lambda vid: [utt("A context sentence.")]))
    state = await run(tmp_path, llm, vs, turns=turns)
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




def test_batch_edge_reads_the_expected_six_turns_before_the_second_batch():
    import yaml

    from onolys_engine.constants import EVALUATIONS_DIR
    from onolys_engine.steps.llm_code import _render_batch
    from onolys_engine.steps.prepare import mark_roles
    from onolys_engine.transcript_v1 import Transcript

    folder = EVALUATIONS_DIR / "miti" / "fixtures"
    spec = yaml.safe_load((folder / "expected.yaml").read_text())["fixtures"]["batch_edge"]
    transcript = Transcript.model_validate(json.loads((folder / spec["transcript"]).read_text()))
    turns, _ = mark_roles(transcript, {"subject": "A", "other": "B"})
    vs = build_volleys(turns, SegmentParams(3, 6, ["question"]))
    payload = _render_batch(turns, vs[25:], 6)
    expected = [rt for rt in turns if rt.turn.id in spec["batch_context_turn_ids"]]
    assert [rt.turn.id for rt in expected] == spec["batch_context_turn_ids"]
    assert payload["context"] == [
        {"speaker": "clinician" if rt.role == "subject" else "client", "text": rt.turn.text}
        for rt in expected
    ]
    assert [t["volley_id"] for t in payload["turns"] if "volley_id" in t] == ["v26", "v27"]


async def test_client_speech_within_the_batch_is_read_only(tmp_path):
    vs, turns = context_volleys([("A", TEXT), ("B", "yeah"), ("A", "Last evidence.")])
    llm = client(lambda req, n: good(req, lambda vid: [utt("yeah")]))
    state = await run(tmp_path, llm, vs, turns=turns, context_turns=0)
    assert user_json(llm.received[0])["context"] == []
    assert len(llm.received) == 1 and state.instances == []
    assert [w.code for w in state.warnings] == ["context_quote"]


def addon_engine(tmp_path, addon):
    """An Engine over a temp combos table; `addon` names the add-on (None for no add-on)."""
    combos = tmp_path / "combos"
    combos.mkdir()
    rows = [
        {"segment": "volley", "coder": "llm.code_batches", "addon": name, "model_kind": "chat"}
        for name in ("extra.md", "none")
    ]
    (combos / "combos.yaml").write_text(yaml.safe_dump(rows))
    (combos / "extra.md").write_text("EXTRA RULES", encoding="utf-8")
    pipe = tmp_path / "pipe"
    pipe.mkdir()
    with_ = {**ARGS, **({"addon": addon} if addon else {})}
    steps = [{"use": "segment.volleys", "with": {"min_other_words": 3, "min_other_chars": 6,
                                                  "break_on": ["question"]}},
             {"use": "llm.code_batches", "with": with_}]
    (pipe / "pipeline.yaml").write_text(yaml.safe_dump({"steps": steps}))
    return Engine(demo_folder(tmp_path / "eval"), load_pipeline(pipe, combos), DEMO)


async def addon_run(tmp_path, addon):
    from onolys_engine.request import RunOptions, RunRequest
    tmp_path.mkdir(exist_ok=True)
    engine = addon_engine(tmp_path, addon)
    llm = client(lambda req, n: good(req))
    state = engine._state(
        RunRequest(transcript=make_state(tmp_path).transcript), RunOptions(llm=llm), None)
    state.volleys = volleys(1)
    state.turns = [RoleTurn(t, "subject") for t in state.volleys[0].turns]
    await code_batches(state, **ARGS)
    return llm.received[0], state.ctx


async def test_named_addon_is_appended_once_after_a_blank_line(tmp_path):
    req, ctx = await addon_run(tmp_path, "extra.md")
    first = next(m.content for m in req.messages if m.cache)
    assert first.endswith("\n\nEXTRA RULES") and first.count("EXTRA RULES") == 1
    assert list(ctx.prompt_hashes) == ["prompts/code.md", "extra.md"]


async def test_no_addon_leaves_prompt_and_hashes_unchanged(tmp_path):
    req, ctx = await addon_run(tmp_path, None)
    first = next(m.content for m in req.messages if m.cache)
    assert "EXTRA RULES" not in first
    assert list(ctx.prompt_hashes) == ["prompts/code.md"]
    with_addon_req, _ = await addon_run(tmp_path / "b", "extra.md")
    stripped = next(m.content for m in with_addon_req.messages if m.cache)
    assert stripped == first + "\n\nEXTRA RULES"


@pytest.mark.parametrize(
    ("batch", "expected_ids"),
    [
        ({"volleys": 2}, [["p1.1", "p1.2", "p2.1"], ["p3.1", "p3.2"]]),
        ({"volleys": "all"}, [["p1.1", "p1.2", "p2.1", "p3.1", "p3.2"]]),
        ({"parts": 2}, [["p1.1", "p1.2"], ["p2.1", "p3.1"], ["p3.2"]]),
        ({"parts": 1}, [["p1.1"], ["p1.2"], ["p2.1"], ["p3.1"], ["p3.2"]]),
    ],
)
def test_part_batches_keep_transcript_order_by_volley_or_by_part(tmp_path, batch, expected_ids):
    state = make_state(tmp_path)
    state.volleys = volleys(3)
    state.parts = [
        Part("p1.1", "t0", "v1", 0, 17, "First thing here."),
        Part("p1.2", "t0", "v1", 18, 36, "Second thing here."),
        Part("p2.1", "t1", "v2", 0, 36, TEXT),
        Part("p3.1", "t2", "v3", 0, 17, "First thing here."),
        Part("p3.2", "t2", "v3", 18, 36, "Second thing here."),
    ]
    unit, limit = llm_code._parse_batch(batch)
    batches = llm_code._build_batches(state, unit, limit, part_mode=True)
    assert [[part.id for part in parts] for parts in batches] == expected_ids


@pytest.mark.parametrize("batch", [{"volleys": 2}, {"volleys": "all"}, {"parts": 2}])
def test_part_batching_skips_empty_batches(tmp_path, batch):
    state = make_state(tmp_path)
    state.volleys = volleys(1)
    unit, limit = llm_code._parse_batch(batch)
    assert llm_code._build_batches(state, unit, limit, part_mode=True) == []


async def test_loaded_part_mode_selects_parts_before_any_model_call(tmp_path):
    from onolys_engine.request import RunOptions, RunRequest

    combos = tmp_path / "combos"
    combos.mkdir()
    (combos / "combos.yaml").write_text(
        "- {segment: parts, coder: llm.code_batches, addon: none, model_kind: chat}\n",
        encoding="utf-8",
    )
    folder = demo_folder(tmp_path / "parts")
    args = {k: v for k, v in ARGS.items() if k != "max_drop_rate"}
    args["batch"] = {"parts": 1}
    steps = [
        {"use": "segment.volleys",
         "with": {"min_other_words": 3, "min_other_chars": 6, "break_on": ["question"]}},
        {"use": "segment.parts"},
        {"use": "llm.code_batches", "with": args},
    ]
    (folder / "pipeline.yaml").write_text(yaml.safe_dump({"steps": steps}), encoding="utf-8")
    engine = Engine(folder, load_pipeline(folder, combos), DEMO)
    llm = client(lambda req, n: good(req))
    state = engine._state(
        RunRequest(transcript=make_state(tmp_path).transcript), RunOptions(llm=llm), None,
    )
    state.ctx.warmed = asyncio.Event()
    state.volleys = volleys(1)
    state.turns = [RoleTurn(state.volleys[0].turns[0], "subject")]
    out = await code_batches(state, **args)
    assert llm.received == []
    assert out.instances == [] and state.ctx.warmed.is_set()


def test_part_batch_renders_context_and_only_its_active_ids():
    turns = role_turns([
        ("B", "Too far back."),
        ("A", "Earlier clinician speech."),
        ("B", "Recent client speech."),
        ("A", "First. Second. Third."),
        ("B", "Interleaved client."),
        ("A", "Interleaved clinician."),
        ("A", "Last."),
        ("B", "After the batch."),
    ])
    parts = [
        Part("p2.1", "t1", "v1", 0, 25, "Earlier clinician speech."),
        Part("p4.1", "t3", "v2", 0, 6, "First."),
        Part("p4.2", "t3", "v2", 7, 14, "Second."),
        Part("p4.3", "t3", "v2", 15, 21, "Third."),
        Part("p6.1", "t5", "v2", 0, 22, "Interleaved clinician."),
        Part("p7.1", "t6", "v2", 0, 5, "Last."),
    ]
    rendered = llm_code._render_batch(turns, [parts[2], parts[5]], 2, parts=parts)
    assert rendered == {
        "context": [
            {"speaker": "clinician", "text": "Earlier clinician speech."},
            {"speaker": "client", "text": "Recent client speech."},
        ],
        "turns": [
            {"speaker": "clinician", "parts": [
                {"text": "First."}, {"id": "p4.2", "text": "Second."}, {"text": "Third."},
            ]},
            {"speaker": "client", "text": "Interleaved client."},
            {"speaker": "clinician", "text": "Interleaved clinician."},
            {"speaker": "clinician", "parts": [{"id": "p7.1", "text": "Last."}]},
        ],
    }


@pytest.fixture
def part_state(tmp_path):
    state = make_state(demo_folder(tmp_path, **{
        "prompts/code.md": "{{ output_format }}",
    }))
    state.ctx.combo = Combo("parts", "llm.code_batches", "segment-parts.md", "chat")
    state.ctx.addon_name = "segment-parts.md"
    state.ctx.addon_text = "Return one code for each active part."
    state.ctx.part_fewshot = "## Examples of coded parts"
    state.volleys = volleys(2)
    state.turns = [RoleTurn(v.turns[0], "subject") for v in state.volleys]
    state.parts = [
        Part("p1.1", "t0", "v1", 0, 17, "First thing here."),
        Part("p1.2", "t0", "v1", 18, 36, "Second thing here."),
        Part("p2.1", "t1", "v2", 0, 17, "First thing here."),
        Part("p2.2", "t1", "v2", 18, 36, "Second thing here."),
    ]
    return state


def part_reply(ids):
    return {"parts": [{"id": part_id, "code": None} for part_id in ids]}


def part_request_ids(req):
    return [part["id"] for turn in user_json(req)["turns"]
            for part in turn.get("parts", []) if "id" in part]


def part_runner(state, llm):
    prompt = llm_code._prompt(state, "prompts/code.md", "fewshot/code.json", part_mode=True)
    return llm_code._Pass(
        llm, prompt, "mid", None, None, None, state.turns, 6, "halve", parts=state.parts,
    )


def test_part_decoder_returns_codes_in_batch_order(part_state):
    batch = part_state.parts[:2]
    reply = make_part_response_model(["a"]).model_validate({
        "parts": [{"id": "p1.2", "code": None}, {"id": "p1.1", "code": "a"}],
    })
    assert llm_code.decode_part_codes(reply, batch) == ["a", None]


@pytest.mark.parametrize(("ids", "mismatch"), [
    (["p1.1"], r"missing=\['p1\.2'\]"),
    (["p1.1", "p1.2", "PRIVATE_TRANSCRIPT"], r"unknown=1 duplicate=0"),
    (["p1.1", "p1.2", "p1.2"], r"duplicate=1"),
    (["p1.1", "PRIVATE_TRANSCRIPT", "PRIVATE_TRANSCRIPT"], r"unknown=1 duplicate=1"),
])
def test_part_decoder_rejects_inexact_id_coverage(part_state, ids, mismatch):
    reply = make_part_response_model(["a"]).model_validate(part_reply(ids))
    with pytest.raises(LLMBadOutput, match=mismatch) as error:
        llm_code.decode_part_codes(reply, part_state.parts[:2])
    assert "PRIVATE_TRANSCRIPT" not in str(error.value)


async def test_bad_part_reply_halves_the_batch_with_one_shared_schema_and_prefix(part_state):
    def handler(req, n):
        if n == 1:
            return part_reply(["p9.1"])
        first, second = part_request_ids(req)
        return {"parts": [{"id": second, "code": None}, {"id": first, "code": "a"}]}

    llm = client(handler)
    attempts = await part_runner(part_state, llm).batch(part_state.parts)
    assert [attempt.codes for attempt in attempts] == [["a", None], ["a", None]]
    assert [part_request_ids(req) for req in llm.received] == [
        ["p1.1", "p1.2", "p2.1", "p2.2"], ["p1.1", "p1.2"], ["p2.1", "p2.2"],
    ]
    schemas = [req.response_model.model_json_schema() for req in llm.received]
    assert schemas[0] == schemas[1] == schemas[2]
    prefixes = [[m.content for m in req.messages if m.cache] for req in llm.received]
    assert prefixes[0] == prefixes[1] == prefixes[2]
    assert '"parts"' in prefixes[0][0]
    assert prefixes[0][0].endswith(
        "Return one code for each active part.\n\n## Examples of coded parts",
    )
    assert llm.received[0].messages[-2].content == "Code the clinician parts in the user message."


async def test_single_part_bad_reply_is_retried_once(part_state):
    llm = client(lambda req, n: part_reply([] if n == 1 else ["p1.1"]))
    (attempt,) = await part_runner(part_state, llm).batch(part_state.parts[:1])
    assert attempt.codes == [None]
    assert [part_request_ids(req) for req in llm.received] == [["p1.1"], ["p1.1"]]
    assert user_json(llm.received[0])["turns"][0]["parts"] == [
        {"id": "p1.1", "text": "First thing here."}, {"text": "Second thing here."},
    ]


@pytest.mark.parametrize(("size", "sent"), [(1, [1, 1]), (4, [4, 2])])
async def test_persistent_wrong_part_id_fails_after_one_retry(part_state, size, sent):
    llm = client(lambda req, n: part_reply(["p9.1"]))
    with pytest.raises(StepFailed) as err:
        await part_runner(part_state, llm).batch(part_state.parts[:size])
    assert isinstance(err.value.__cause__, LLMBadOutput)
    assert [len(part_request_ids(req)) for req in llm.received] == sent


async def test_part_step_uses_the_shared_warm_path(part_state):
    llm = client(lambda req, n: part_reply(part_request_ids(req)))
    part_state.ctx.llm = llm
    part_state.ctx.warmed = asyncio.Event()
    args = {k: v for k, v in ARGS.items() if k != "max_drop_rate"}
    await code_batches(part_state, **{**args, "batch": {"parts": 2}})
    assert part_state.ctx.warmed.is_set()
    assert llm.events == [("start", 0), ("end", 0), ("start", 1), ("end", 1)]
    assert [part_request_ids(req) for req in llm.received] == [["p1.1", "p1.2"], ["p2.1", "p2.2"]]


async def test_part_instances_keep_transcript_order_when_batches_cut_a_volley(part_state):
    def handler(req, n):
        first, second = part_request_ids(req)
        return {"parts": [{"id": second, "code": None}, {"id": first, "code": "a"}]}

    part_state.ctx.llm = client(handler)
    part_state.volleys = [Volley("v1", [rt.turn for rt in part_state.turns])]
    part_state.parts = [replace(part, volley_id="v1") for part in part_state.parts]
    args = {k: v for k, v in ARGS.items() if k != "max_drop_rate"}
    state = await code_batches(part_state, **{**args, "batch": {"parts": 2}})

    assert [part_request_ids(req) for req in state.ctx.llm.received] == [
        ["p1.1", "p1.2"], ["p2.1", "p2.2"],
    ]
    assert [(i.id, i.turn_id, i.start, i.end, i.quote, i.volley_id) for i in state.instances] == [
        ("i1", "t0", 0, 17, "First thing here.", "v1"),
        ("i2", "t0", 18, 36, "Second thing here.", "v1"),
        ("i3", "t1", 0, 17, "First thing here.", "v1"),
        ("i4", "t1", 18, 36, "Second thing here.", "v1"),
    ]
    assert [(i.code, i.counted, i.uncounted_reason, i.rationale) for i in state.instances] == [
        ("a", True, None, ""),
        (None, False, "uncoded", ""),
        ("a", True, None, ""),
        (None, False, "uncoded", ""),
    ]
    assert state.coverage["covered_words"] == state.coverage["clinician_words"] == 12
    assert state.coverage["residual_words"] == 0
    assert state.warnings == []
