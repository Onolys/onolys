"""The MITI evaluation end to end on replayed replies: stages, n_runs, spans, deadline, failures.

Code and globals replies come from the recorded good_practice replies, tips are the golden
report's own; each test changes what the client answers."""

import asyncio
import copy
import json
import logging
from pathlib import Path

import jsonschema
import pytest
from helpers.report_fixtures import REPORT_SCHEMA, load

from onolys_engine import Engine, RunOptions, RunRequest, Transcript
from onolys_engine.implementation.core.protocol import load_protocol
from onolys_engine.implementation.llm import (
    FixtureClient,
    LLMBadOutput,
    LLMUnavailable,
    MetricsCollector,
)
from onolys_engine.implementation.scoring.result import MitiResult
from onolys_engine.implementation.utils.constants import EVALUATIONS_DIR, SHARED_DIR
from onolys_engine.implementation.utils.errors import (
    AllRunsFailed,
    InputError,
    InvalidCodedSpan,
    RunAborted,
    SessionTooLong,
)

pytestmark = pytest.mark.unit

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "miti"
PACKAGED = EVALUATIONS_DIR / "miti" / "fixtures" / "evaluation"
GOLD = FIX / "golden" / "good_practice"
SMAP = {"subject": "A", "other": "B"}
GOAL = "walk more during the working week"
STAGES = ["code", "tips", "assemble"]


def _recorded(key):
    for f in GOLD.glob("*.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        if key in d:
            return d
    raise AssertionError(key)


CODE, GLOBALS = _recorded("volleys"), _recorded("globals")
TIPS = [
    {**t, "quote": {"turn_id": t["quote"]["turn_id"], "text": t["quote"]["text"]}}
    for t in load("report_no_rating.json")["tips"]
]


def transcript():
    return Transcript.model_validate_json((FIX / "good_practice.json").read_text(encoding="utf-8"))


def untimed():
    t = transcript()
    return t.model_copy(update={"duration_ms": None, "turns": [
        x.model_copy(update={"start_ms": None, "end_ms": None}) for x in t.turns]})


def code_reply(req):
    asked = {t["volley_id"] for t in json.loads(req.messages[-1].content)["turns"] if "volley_id" in t}
    out = copy.deepcopy(CODE)
    out["volleys"] = [v for v in out["volleys"] if v["volley_id"] in asked]
    return out


def reflections_reply(req):
    """Confirm the code pass's sr/cr label for every reflection the judge is asked about."""
    labels = {u["quote"]: u["code"] for v in CODE["volleys"] for u in v["utterances"]}
    items = json.loads(req.messages[-1].content)["items"]
    return {"items": [{"item": i["item"], "markers": [], "label": labels[i["reflection"]]}
                      for i in items]}


class Replies:
    """Answers by response type; `code`/`globals`/`tips` override one, and are called with the
    request and the 1-based count of calls of that type."""

    def __init__(self, **handlers):
        self.handlers = handlers
        self.count = {"code": 0, "globals": 0, "tips": 0, "reflections": 0}

    def __call__(self, req):
        kind = {"CodeResponse": "code", "GlobalsResponse": "globals", "TipsResponse": "tips",
                "ReflectionsResponse": "reflections"}[req.response_model.__name__]
        self.count[kind] += 1
        handler = self.handlers.get(kind)
        if handler is not None:
            return handler(req, self.count[kind])
        return {"code": lambda: code_reply(req), "globals": lambda: copy.deepcopy(GLOBALS),
                "tips": lambda: {"tips": TIPS},
                "reflections": lambda: reflections_reply(req)}[kind]()


def client(**handlers):
    return FixtureClient(replies=Replies(**handlers))


def bad(req, n):
    return LLMBadOutput("truncated")


class Rec:
    def __init__(self):
        self.events = []

    def __call__(self, stage, status):
        self.events.append((stage, status))

    def seq(self, stage):
        return [s for st, s in self.events if st == stage]


async def go(llm=None, *, cb=None, tr=None, metrics=None, deadline=None, **request):
    request = {"speaker_map": SMAP, "change_goal": GOAL, **request}
    return await Engine.load("miti").run(
        RunRequest(transcript=tr or transcript(), **request),
        RunOptions(llm=llm or client(), progress=cb, metrics=metrics, deadline=deadline,
                   request_id="req-1"),
    )


def codes(out):
    return [w["code"] for w in out.output["warnings"]]


async def test_happy_path_stage_events_and_output():
    cb = Rec()
    out = await go(cb=cb)
    assert cb.events == [(s, st) for s in STAGES for st in ("started", "done")]
    assert set(out.artifacts) == {"code", "tips"}
    MitiResult.model_validate(out.artifacts["code"])
    assert len(out.artifacts["tips"]["valid"]) == 3
    assert len(out.output["tips"]) == 3 and "tips_failed" not in codes(out)
    assert len(out.output["scorecard"]) == 14
    assert out.output["request_id"] == "req-1"
    ri = out.output["run_info"]
    assert ri["evaluation"]["engine"] == "miti" and ri["miti"]["engine"] == "miti"
    assert set(ri["miti"]["routes"]) == {"mid"}
    assert ri["miti"]["pack"]["hash"] == load_protocol("miti-4.2.1").hash
    assert out.run_info.validation == {"attempts": 1}


async def test_report_validates_against_the_schema():
    out = await go()
    jsonschema.validate(out.output, json.loads(REPORT_SCHEMA.read_text(encoding="utf-8")))


async def test_stages_are_emitted_in_order_with_assemble_last():
    cb = Rec()
    await go(cb=cb)
    assert cb.events[0] == ("code", "started") and cb.events[-1] == ("assemble", "done")
    assert cb.events.index(("code", "done")) < cb.events.index(("tips", "started"))
    assert cb.events.index(("tips", "done")) < cb.events.index(("assemble", "started"))


def rendered(caplog):
    return "\n".join(f"{r.getMessage()} {getattr(r, 'fields', {})}" for r in caplog.records)


async def test_raising_callback_is_ignored(caplog):
    caplog.set_level(logging.INFO)

    def boom(stage, status):
        raise ValueError("cb exploded")

    assert (await go(cb=boom)).output
    assert "cb exploded" not in rendered(caplog)


async def test_aborting_callback_stops_the_run():
    seen = []

    def stop(stage, status):
        seen.append((stage, status))
        if (stage, status) == ("code", "done"):
            raise RunAborted("cancelled")

    with pytest.raises(RunAborted):
        await go(cb=stop)
    assert ("tips", "started") not in seen


async def test_whole_session_records_the_span_without_a_window():
    out = await go()
    res = out.artifacts["code"]
    assert res["coded_span"] is None
    assert res["run_info"]["span"]["mode"] == "whole"
    assert out.output["run_info"]["miti"]["span"]["mode"] == "whole"


@pytest.mark.parametrize("span", [{"start_ms": 0, "end_ms": 600000}, {"start_turn": 0, "end_turn": 10}])
async def test_explicit_span_is_honored_and_echoed(span):
    llm = client()
    out = await go(llm, coded_span=span)
    assert {k: v for k, v in out.artifacts["code"]["coded_span"].items() if v is not None} == span
    assert {k: v for k, v in out.output["header"]["coded_span"].items() if v is not None} == span
    assert out.artifacts["code"]["run_info"]["span"]["mode"] == "explicit"
    asked = [v for r in llm.received if r.response_model.__name__ == "CodeResponse"
             for v in json.loads(r.messages[-1].content)["turns"] if "volley_id" in v]
    assert 0 < len(asked) < len(CODE["volleys"])
    jsonschema.validate(out.output, json.loads(REPORT_SCHEMA.read_text()))


async def test_over_duration_fails_before_any_model_call():
    t = transcript()
    t.turns[-1] = t.turns[-1].model_copy(update={"end_ms": 1500001})
    llm = client()
    with pytest.raises(SessionTooLong, match="narrower coded_span") as error:
        await go(llm, tr=t)
    assert error.value.code == "session_too_long" and llm.received == []


@pytest.mark.parametrize("span", [{"start_ms": 0, "end_ms": 600000}, {"start_turn": 0, "end_turn": 999}])
async def test_invalid_span_fails_before_any_model_call(span):
    llm = client()
    with pytest.raises(InvalidCodedSpan, match="invalid_coded_span") as error:
        await go(llm, tr=untimed(), coded_span=span)
    assert error.value.code == "invalid_coded_span" and llm.received == []


async def test_turn_span_on_an_untimed_transcript_reaches_the_report():
    span = {"start_turn": 0, "end_turn": 10}
    out = await go(tr=untimed(), coded_span=span)
    assert {k: v for k, v in out.output["header"]["coded_span"].items() if v is not None} == span
    assert out.output["run_info"]["miti"]["span"]["end_turn"] == 10


async def test_one_run_aggregates_to_itself():
    res = (await go()).artifacts["code"]
    assert res["n_runs"] == 1 and len(res["results"]) == 1
    for k, v in res["results"][0]["counts"].items():
        s = res["aggregate"]["counts"][k]
        assert s["mean"] == s["min"] == s["max"] == v and s["values"] == [v]


async def test_three_runs_average_with_one_failed_run():
    def code(req, n):
        return LLMUnavailable("down") if n == 2 else code_reply(req)

    out = await go(client(code=code), n_runs=3)
    res = out.artifacts["code"]
    assert len(res["results"]) == 2 and res["n_runs"] == 3 and res["run_info"]["n_runs"] == 3
    failed = [w for w in res["warnings"] if w["code"] == "run_failed"]
    assert len(failed) == 1 and "failed" in failed[0]["detail"]
    for st in res["aggregate"]["counts"].values():
        assert len(st["values"]) == 2
        assert st["mean"] == sum(st["values"]) / 2 and st["min"] == min(st["values"])
    assert "run_failed" in codes(out)


async def test_three_runs_with_different_codings_differ_per_run():
    def code(req, n):
        r = code_reply(req)
        if n == 2:  # one run codes nothing
            for v in r["volleys"]:
                for u in v["utterances"]:
                    u["code"] = None
        return r

    res = (await go(client(code=code), n_runs=3)).artifacts["code"]
    q = res["aggregate"]["counts"]["question"]
    assert len(q["values"]) == 3 and 0 in q["values"] and q["min"] == 0 and q["max"] > 0
    assert q["mean"] == pytest.approx(sum(q["values"]) / 3)


async def test_later_runs_start_after_the_first_code_call_returned():
    llm = client()
    await go(llm, n_runs=2)
    code = [i for i, r in enumerate(llm.received) if r.response_model.__name__ == "CodeResponse"]
    done = llm.events.index(("end", code[0]))
    started_before = [i for kind, i in llm.events[:done] if kind == "start"
                      and llm.received[i].response_model.__name__ == "CodeResponse" and i != code[0]]
    assert started_before == [] and len(code) == 2


async def test_all_runs_failed_raises_and_there_is_no_report():
    cb = Rec()
    with pytest.raises(AllRunsFailed) as e:
        await go(client(globals=bad), n_runs=2, cb=cb)
    assert e.value.code == "run_failed"
    assert cb.seq("code") == ["started", "failed"] and cb.seq("tips") == [] and cb.seq("assemble") == []


async def test_coding_failure_chains_its_cause_and_skips_tips():
    llm = client(code=lambda req, n: LLMUnavailable("down"))
    with pytest.raises(AllRunsFailed) as e:
        await go(llm)
    assert isinstance(e.value.__cause__, LLMUnavailable)
    assert not [r for r in llm.received if r.response_model.__name__ == "TipsResponse"]


async def test_tips_failure_degrades_to_a_warning():
    cb = Rec()
    out = await go(client(tips=bad), cb=cb)
    assert out.output["tips"] == [] and "tips_failed" in codes(out)
    assert cb.seq("tips") == ["started", "failed"] and cb.seq("assemble") == ["started", "done"]
    assert out.artifacts["code"]["results"]


async def test_a_deadline_in_the_past_raises_timeout():
    cb = Rec()
    with pytest.raises(TimeoutError):
        await go(cb=cb, deadline=asyncio.get_running_loop().time() - 1)
    assert ("assemble", "done") not in cb.events


async def test_a_deadline_during_a_call_cancels_the_run():
    llm = client()
    original = llm._answer

    async def slow(req, metrics):
        await asyncio.sleep(5)
        return await original(req, metrics)

    llm._answer = slow
    cb = Rec()
    with pytest.raises(TimeoutError):
        await go(llm, cb=cb, deadline=asyncio.get_running_loop().time() + 0.2)
    assert cb.seq("code")[-1] == "failed"


async def test_a_future_deadline_is_not_hit():
    assert (await go(deadline=asyncio.get_running_loop().time() + 60)).output


async def test_an_unvalidated_language_adds_a_warning():
    out = await go(language="de")
    res = out.artifacts["code"]
    assert res["language"] == "de"
    assert "language_not_validated" in [w["code"] for w in res["warnings"]]


async def test_zero_runs_is_an_input_error():
    with pytest.raises(InputError):
        await go(n_runs=0)


async def test_usage_is_split_between_the_coding_and_the_evaluation_part():
    llm = client()
    metrics = MetricsCollector()
    out = await go(llm, metrics=metrics)
    code_calls = len([r for r in llm.received if r.response_model.__name__ != "TipsResponse"])
    assert out.output["run_info"]["miti"]["usage"]["calls"] == code_calls
    assert out.output["run_info"]["evaluation"]["usage"]["calls"] == 1  # the tips call
    assert len(metrics.records) == len(llm.received)
    assert out.run_info.usage.calls == len(llm.received)


async def test_a_reused_collector_counts_only_the_current_run():
    metrics = MetricsCollector()
    first = await go(metrics=metrics)
    second = await go(metrics=metrics)
    assert first.run_info.usage.calls == second.run_info.usage.calls == 4  # + reflection judge
    assert len(metrics.records) == 8


async def test_usage_survives_a_failed_run_in_the_callers_collector():
    metrics = MetricsCollector()
    with pytest.raises(AllRunsFailed):
        await go(client(code=bad), metrics=metrics)
    assert metrics.records and all(r["unit"] for r in metrics.records)


async def test_provenance_lists_the_prompt_files_and_the_route_used():
    out = await go()
    miti_hashes = set(out.output["run_info"]["miti"]["prompt_hashes"])
    assert {"../../shared/prompts/code.md", "../../shared/prompts/globals.md"} <= miti_hashes
    # Shared instructions and examples now contribute to the protocol pack hash.
    assert out.output["run_info"]["miti"]["pack"]["hash"] == Engine.load("miti").protocol().hash
    evaluation = out.output["run_info"]["evaluation"]
    assert "../../shared/prompts/tips.md" in evaluation["prompt_hashes"]
    assert "../../shared/report.yaml" in evaluation["prompt_hashes"]
    [route] = evaluation["routes"].values()
    assert route["litellm_id"] == route["provider"] == "fixture"
    assert route["temperature_effective"] is None
    assert out.output["header"]["models"] == {"mid": "fixture"}


async def test_a_changed_prompt_changes_its_hash_only(tmp_path):
    import shutil

    folder = tmp_path / "evaluations" / "miti"
    shutil.copytree(EVALUATIONS_DIR / "miti", folder, ignore=shutil.ignore_patterns("fixtures"))
    shutil.copytree(SHARED_DIR, tmp_path / "shared")
    before = (await go()).output["run_info"]["miti"]["prompt_hashes"]
    prompt = tmp_path / "shared/prompts/code.md"
    prompt.write_text(prompt.read_text() + "\nExtra instruction.\n")
    out = await Engine.load(folder).run(
        RunRequest(transcript=transcript(), speaker_map=SMAP, change_goal=GOAL),
        RunOptions(llm=FixtureClient(replies=Replies()), request_id="req-1"),
    )
    after = out.output["run_info"]["miti"]["prompt_hashes"]
    assert {k for k in before if before[k] != after[k]} == {"../../shared/prompts/code.md"}


async def test_logs_hold_no_transcript_text(caplog):
    caplog.set_level(logging.DEBUG)
    await go()
    with pytest.raises(AllRunsFailed):
        await go(client(code=bad))
    assert caplog.records
    for needle in ("walk more", "What makes walking", "kids", "blocking"):
        assert needle not in rendered(caplog)

