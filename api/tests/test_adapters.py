import json

import pytest
from engine_data import REPORT_SCHEMA
from jsonschema import Draft202012Validator
from onolys_engine import RunOptions, Transcript

from onolys_api.adapters import AdapterError, FakeEvaluation, FakeStt, build_adapters
from onolys_api.adapters import fake as f
from onolys_api.config import Settings
from onolys_api.transcription import AudioRef, SttParams, Word
from onolys_api.transcription.base import words_to_turns
from onolys_api.transcription.fixture import FixtureStt, uri_hash

pytestmark = pytest.mark.unit

REPORT = Draft202012Validator(json.loads(REPORT_SCHEMA.read_text()))
AUDIO = AudioRef(uri="gs://b/u/s/audio/canonical.flac", mime="audio/flac", duration_ms=1000)
CTX = RunOptions(request_id="req-1")
PARAMS = {"change_goal": "cut back", "seed": "sess-1", "language": "en",
          "n_runs": 2, "preset": "default", "code_version": "abc"}  # fmt: skip


def sparams(title: str | None = None) -> SttParams:
    opts = {f.STUB_TITLE_KEY: title} if title else {}
    return SttParams(provider="fake", model="fake", options=opts)


async def transcribe(adapter: FakeStt, title: str | None = None) -> Transcript | None:
    h = await adapter.start(AUDIO, sparams(title))
    return (await adapter.poll(h)).transcript


async def evaluate(title: str = "", events=None, adapter=None):
    stt = FakeStt()
    completion = await stt.poll(await stt.start(AUDIO, sparams()))
    t = completion.transcript
    cb = (lambda s, st: events.append((s, st))) if events is not None else None
    ev = adapter or FakeEvaluation()
    return await ev.run(CTX, t, {"subject": "S1"}, {**PARAMS, "stt_run": completion.run.model_dump(), f.STUB_TITLE_KEY: title}, cb)


# ---- Stt ----


async def test_stt_deterministic_and_counts_starts():
    a, b = FakeStt(), FakeStt()
    assert (await transcribe(a)) == (await transcribe(b))
    assert (await transcribe(a)).model_dump() == (await transcribe(b)).model_dump()
    assert a.start_calls == 2 and len(a.started) == 2
    h1 = await a.start(AUDIO, sparams())
    assert h1 == f"fake-stt:{h1.split(':')[1]}:3"  # handle is JSON-serialisable and stable


async def test_stt_ok_shape():
    t = await transcribe(FakeStt())
    words = sum(len(x.text.split()) for x in t.turns)
    assert {x.speaker for x in t.turns} == {"S1", "S2"} and words >= 50
    assert "stt_run" not in t.model_dump()


async def test_stt_poll_not_ready_then_ready_without_resubmit():
    a = FakeStt(polls_before_ready=2)
    h = await a.start(AUDIO, sparams())
    assert await a.poll(h) is None and await a.poll(h) is None
    assert await a.poll(h) is not None
    assert a.start_calls == 1


async def test_stt_no_speech():
    assert (await transcribe(FakeStt(), f"x {f.FAIL_NO_SPEECH}")).turns == []


async def test_stt_one_speaker():
    t = await transcribe(FakeStt(), f.FAIL_SPEAKERS)
    assert {x.speaker for x in t.turns} == {"S1"}


async def test_stt_transcription_failed():
    a = FakeStt()
    h = await a.start(AUDIO, sparams(f.FAIL_TRANSCRIPTION))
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
    assert a == b
    assert not list(REPORT.iter_errors(a.report))
    assert a.report["reasons_audit"]["status"] == "skipped" and a.report["warnings"] == []
    assert a.report["header"]["stt"]["provider"] == "fake"
    t = await transcribe(FakeStt())
    texts = {x.id: x.text for x in t.turns}
    for tip in a.report["tips"]:  # quotes are real transcript substrings
        q = tip["quote"]
        assert texts[q["turn_id"]][q["start"] : q["end"]] == q["text"]


async def test_eval_no_rating_valid():
    o = await evaluate()
    assert not list(REPORT.iter_errors(o.report))
    assert o.report["reasons_audit"]["status"] == "skipped"
    assert o.report["aggregates"]["within_one_share"] is None


@pytest.mark.parametrize("span", [
    {"start_turn": 1, "end_turn": 4},
    {"start_ms": 1000, "end_ms": 4000},
    {"start_ms": 1500, "end_ms": 3500},
], ids=["turn-bounds", "time-bounds", "time-overlap"])
async def test_eval_evidence_stays_within_explicit_span(span):
    transcript = Transcript.model_validate({"turns": [
        {"id": f"t{i}", "speaker": speaker, "text": f"Synthetic turn {i}.",
         "start_ms": i * 1000, "end_ms": (i + 1) * 1000}
        for i, speaker in enumerate(["S1", "S1", "S2", "S1", "S1", "S2"])
    ]})
    output = await FakeEvaluation().run(
        CTX, transcript, {"subject": "S1"}, {**PARAMS, "coded_span": span}
    )
    expected = [(transcript.turns[i].id, transcript.turns[i].text) for i in (1, 3)]
    code = output.artifacts["code"]
    for run in code["results"]:
        assert [(x["turn_id"], x["quote"]) for x in run["instances"]] == expected
        assert run["counts"] == {"reflection_simple": 1, "question": 1}
    for tips in (output.report["tips"], output.artifacts["tips"]["valid"]):
        assert [(x["quote"]["turn_id"], x["quote"]["text"]) for x in tips] == expected
    assert output.report["header"]["coded_span"] == code["coded_span"] == span
    assert code["run_info"]["span"] == {
        "mode": "explicit", "seed": PARAMS["seed"], **span, "duration_s": 6,
    }
    assert not list(REPORT.iter_errors(output.report))


async def test_progress_every_stage_started_then_terminal():
    ev: list = []
    await evaluate(events=ev)
    assert ev == [("code", "started"), ("code", "done"), ("tips", "started"),
                  ("tips", "done"), ("assemble", "started"), ("assemble", "done")]  # fmt: skip


async def test_inject_code_failed():
    ev: list = []
    with pytest.raises(AdapterError) as e:
        await evaluate(f"t {f.FAIL_CODE}", events=ev)
    assert e.value.code == "code_failed" and ("code", "failed") in ev
    assert ("assemble", "started") not in ev


async def test_inject_tips_failed_partial_report():
    ev: list = []
    o = await evaluate(f.FAIL_TIPS, events=ev)
    assert not list(REPORT.iter_errors(o.report))
    assert o.report["tips"] == [] and {"code": "tips_failed"} in o.report["warnings"]
    assert ("tips", "failed") in ev and ("assemble", "done") in ev
    assert set(o.artifacts) == {"code", "tips"}


async def test_fake_report_uses_whole_session_and_engine_run_info():
    o = await evaluate()
    assert o.report["header"]["coded_span"] is None
    assert set(o.report["run_info"]) == {"evaluation", "miti"} and o.report["run_info"]["miti"]
    assert set(o.artifacts) == {"code", "tips"}


async def test_no_progress_cb_ok():
    assert (await evaluate()).report["request_id"] == "req-1"


# ---- switch ----


def test_build_adapters_stub_and_real():
    a = build_adapters(Settings(env="test", adapters="stub"))
    assert isinstance(a.stt, FakeStt) and isinstance(a.evaluation, FakeEvaluation)
    r = build_adapters(Settings(env="test", adapters="real"))
    assert type(r.stt).__name__ == "RealStt" and type(r.evaluation).__name__ == "RealEvaluation"
