import json

import pytest
from helpers.engine_data import REPORT_SCHEMA
from helpers.providers import RecordingEvaluation
from jsonschema import Draft202012Validator
from onolys_engine import AllRunsFailed, InputError, RunOptions, Transcript

from onolys_api.external.stt import providers as p
from onolys_api.external.stt.providers import FixtureStt, uri_hash
from onolys_api.external.stt.types import AudioRef, SttParams, Word, words_to_turns
from onolys_api.factory import build_adapters
from onolys_api.pipeline.engine import RealEvaluation
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import (
    STUB_FAIL_CODE,
    STUB_FAIL_NO_SPEECH,
    STUB_FAIL_SPEAKERS,
    STUB_FAIL_TIPS,
    STUB_FAIL_TRANSCRIPTION,
    STUB_HINT_KEY,
)
from onolys_api.utils.errors import AdapterError

pytestmark = pytest.mark.unit

REPORT = Draft202012Validator(json.loads(REPORT_SCHEMA.read_text()))
AUDIO = AudioRef(uri="gs://b/u/s/audio/canonical.flac", mime="audio/flac", duration_ms=1000)
CTX = RunOptions(request_id="req-1")
PARAMS = {"change_goal": "cut back", "language": "en",
          "n_runs": 2, "preset": "default", "code_version": "abc"}  # fmt: skip


def sparams(title: str | None = None) -> SttParams:
    opts = {STUB_HINT_KEY: p.stub_hint(title)} if title else {}
    return SttParams(provider="fixture", model="fixture", options=opts)


async def transcribe(adapter: FixtureStt, title: str | None = None) -> Transcript | None:
    h = await adapter.start(AUDIO, sparams(title))
    return (await adapter.poll(h)).transcript


async def evaluate(title: str = "", events=None, adapter=None):
    stt = FixtureStt()
    completion = await stt.poll(await stt.start(AUDIO, sparams()))
    t = completion.transcript
    cb = (lambda s, st: events.append((s, st))) if events is not None else None
    ev = adapter or RecordingEvaluation()
    return await ev.run(CTX, t, {"subject": "S1"}, {**PARAMS, "stt_run": completion.run.model_dump(), STUB_HINT_KEY: p.stub_hint(title)}, cb)


# ---- Stt ----


async def test_stt_deterministic_and_counts_starts():
    a, b = FixtureStt(), FixtureStt()
    assert (await transcribe(a)) == (await transcribe(b))
    assert (await transcribe(a)).model_dump() == (await transcribe(b)).model_dump()
    assert a.submits == 2 and len(a.started) == 2
    h1 = await a.start(AUDIO, sparams())
    assert json.loads(h1)["handle"].endswith(":3")  # handle is the router's JSON shape


async def test_stt_ok_shape():
    t = await transcribe(FixtureStt())
    words = sum(len(x.text.split()) for x in t.turns)
    assert {x.speaker for x in t.turns} == {"S1", "S2"} and words >= 50
    assert "stt_run" not in t.model_dump()


async def test_stt_poll_not_ready_then_ready_without_resubmit():
    a = FixtureStt(polls_before_ready=2)
    h = await a.start(AUDIO, sparams())
    assert await a.poll(h) is None and await a.poll(h) is None
    assert await a.poll(h) is not None
    assert a.submits == 1


async def test_stt_no_speech():
    assert (await transcribe(FixtureStt(), f"x {STUB_FAIL_NO_SPEECH}")).turns == []


async def test_stt_one_speaker():
    t = await transcribe(FixtureStt(), STUB_FAIL_SPEAKERS)
    assert {x.speaker for x in t.turns} == {"S1"}


async def test_stt_transcription_failed():
    a = FixtureStt()
    h = await a.start(AUDIO, sparams(STUB_FAIL_TRANSCRIPTION))
    with pytest.raises(AdapterError) as e:
        await a.poll(h)
    assert e.value.code == "transcription_failed"


async def test_fixture_stt_replays_and_counts_submits():
    words = [Word(text="hi", start_ms=0, end_ms=100, speaker="A")]
    fx = FixtureStt({uri_hash(AUDIO.uri): words})
    h = await fx.start(AUDIO, sparams())
    t = await fx.poll(h)
    assert fx.submits == 1 and t.transcript.turns == words_to_turns(words)


# ---- Evaluation ----


async def test_eval_deterministic_and_schema_valid():
    a, b = await evaluate(), await evaluate()
    assert a.artifacts["code"]["results"] == b.artifacts["code"]["results"]
    assert a.artifacts["tips"] == b.artifacts["tips"]
    assert a.report["scorecard"] == b.report["scorecard"]
    assert not list(REPORT.iter_errors(a.report))
    assert a.report["header"]["stt"]["provider"] == "fixture"
    t = await transcribe(FixtureStt())
    texts = {x.id: x.text for x in t.turns}
    for tip in a.report["tips"]:  # quotes are real transcript substrings
        q = tip["quote"]
        assert texts[q["turn_id"]][q["start"] : q["end"]] == q["text"]


async def test_eval_report_has_all_miti_rows():
    o = await evaluate()
    assert not list(REPORT.iter_errors(o.report))
    assert len(o.report["scorecard"]) == 14
    assert len(o.report["globals"]) == 4 and len(o.report["behaviours"]) == 10


@pytest.mark.parametrize("span", [
    {"start_turn": 1, "end_turn": 18},
    {"start_ms": 55_000, "end_ms": 985_000},
    {"start_ms": 56_000, "end_ms": 984_000},
], ids=["turn-bounds", "time-bounds", "time-overlap"])
async def test_eval_evidence_stays_within_explicit_span(span):
    from helpers.engine_fixtures import SUBJECT, TRANSCRIPT
    from onolys_engine import CodedSpan, Engine

    output = await RecordingEvaluation().run(
        CTX, TRANSCRIPT, {"subject": SUBJECT}, {**PARAMS, "coded_span": span}
    )
    selected = Engine.load("miti").check_input(TRANSCRIPT, CodedSpan.model_validate(span))
    texts = {t.id: t.text for t in selected if t.speaker == SUBJECT}
    code = output.artifacts["code"]
    assert any(run["instances"] for run in code["results"])
    for run in code["results"]:
        for item in run["instances"]:
            assert texts[item["turn_id"]][item["start"]:item["end"]] == item["quote"]
    assert output.report["tips"]
    for tips in (output.report["tips"], output.artifacts["tips"]["valid"]):
        for item in tips:
            q = item["quote"]
            assert texts[q["turn_id"]][q["start"]:q["end"]] == q["text"]
    assert output.report["header"]["coded_span"] == code["coded_span"] == span
    assert code["run_info"]["span"]["mode"] == "explicit"
    assert not list(REPORT.iter_errors(output.report))


async def test_arbitrary_dialogue_does_not_invent_fixture_evidence():
    transcript = Transcript.model_validate({"turns": [
        {"id": f"x{i}", "speaker": "S1" if i % 2 else "S2",
         "text": f"Unmatched synthetic statement number {i}."}
        for i in range(20)
    ]})
    output = await RecordingEvaluation().run(
        CTX, transcript, {"subject": "S1"},
        {**PARAMS, "coded_span": {"start_turn": 2, "end_turn": 18}},
    )
    assert all(not r["instances"] for r in output.artifacts["code"]["results"])
    assert output.report["tips"] == []
    assert not list(REPORT.iter_errors(output.report))


async def test_stub_engine_rejects_too_few_turns():
    transcript = Transcript.model_validate({"turns": [
        {"id": "x", "speaker": "S1", "text": "One synthetic turn."}
    ]})
    with pytest.raises(InputError, match="fewer than 5"):
        await RecordingEvaluation().run(CTX, transcript, {"subject": "S1"}, PARAMS)


async def test_progress_every_stage_started_then_terminal():
    ev: list = []
    await evaluate(events=ev)
    assert ev == [("code", "started"), ("code", "done"), ("tips", "started"),
                  ("tips", "done"), ("assemble", "started"), ("assemble", "done")]  # fmt: skip


async def test_inject_code_failed():
    ev: list = []
    with pytest.raises(AllRunsFailed):
        await evaluate(f"t {STUB_FAIL_CODE}", events=ev)
    assert ("code", "failed") in ev
    assert ("assemble", "started") not in ev


async def test_inject_tips_failed_partial_report():
    ev: list = []
    o = await evaluate(STUB_FAIL_TIPS, events=ev)
    assert not list(REPORT.iter_errors(o.report))
    assert o.report["tips"] == [] and "tips_failed" in {w["code"] for w in o.report["warnings"]}
    assert ("tips", "failed") in ev and ("assemble", "done") in ev
    assert set(o.artifacts) == {"code", "tips"}


async def test_fixture_report_uses_whole_session_and_engine_run_info():
    o = await evaluate()
    assert o.report["header"]["coded_span"] is None
    assert set(o.report["run_info"]) == {"evaluation", "miti"} and o.report["run_info"]["miti"]
    assert set(o.artifacts) == {"code", "tips"}


async def test_no_progress_cb_ok():
    assert (await evaluate()).report["request_id"] == "req-1"


# ---- switch ----


def test_build_adapters_stub_and_real():
    a = build_adapters(Settings(env="test", adapters="stub"))
    assert isinstance(a.stt, FixtureStt) and isinstance(a.evaluation, RealEvaluation)
    r = build_adapters(Settings(env="test", adapters="real"))
    assert type(r.stt).__name__ == "RealStt" and type(r.evaluation).__name__ == "RealEvaluation"
