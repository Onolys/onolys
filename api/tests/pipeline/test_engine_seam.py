"""The engine seam. The run passes `seed` (the session id), the optional caller span,
and never a rating: a run with or without a submitted card gives the same report."""

import inspect

import pytest
from helpers.providers import RecordingEvaluation

from onolys_api.data import docs as data_docs
from onolys_api.pipeline.engine import Evaluation, RealEvaluation
from pipeline.test_run import env, swap_eval  # noqa: F401,F811

pytestmark = pytest.mark.integration


class Capture(RecordingEvaluation):
    async def run(self, ctx, transcript, speaker_map, params, progress_cb=None):
        self.seen = {"params": dict(params), "map": speaker_map}
        return await super().run(ctx, transcript, speaker_map, params, progress_cb)


async def test_absent_span_passes_whole_session(env):  # noqa: F811
    cap = Capture()
    swap_eval(env, cap)
    sid = await env.finished()
    assert data_docs.get_session(env.db, env.uid, sid).coded_span is None  # card span is ignored
    assert cap.seen["params"]["seed"] == sid
    assert cap.seen["params"]["coded_span"] is None


async def test_real_adapter_forwards_seed_and_caller_span(monkeypatch):
    from onolys_engine import Engine, RunOptions, Transcript

    seen = {}

    async def run_engine(self, request, options=None):
        seen["request"] = request
        raise RuntimeError("stop")

    monkeypatch.setattr(Engine, "run", run_engine)
    ev = RealEvaluation(llm_factory=lambda preset: object())
    ctx = RunOptions(request_id="r1")
    params = {"seed": "sess-1", "coded_span": {"start_turn": 0, "end_turn": 18}, "preset": None}
    with pytest.raises(RuntimeError):
        await ev.run(ctx, Transcript(turns=[]), {"subject": "S1"}, params)
    request = seen["request"]
    assert request.seed == "sess-1" and request.coded_span.model_dump() == params["coded_span"]
    assert request.speaker_map == {"subject": "S1"}


def test_seam_has_no_pack_or_rating():
    for fn in (Evaluation.run, RealEvaluation.run, RecordingEvaluation.run):
        names = list(inspect.signature(fn).parameters)
        assert names == ["self", "ctx", "transcript", "speaker_map", "params", "progress_cb"]


async def test_rating_ignored(env):  # noqa: F811
    cap = Capture()
    swap_eval(env, cap)
    rated = await env.finished("same")
    with_card = dict(cap.seen)
    unrated = await env.start("same", rate=False)
    assert (await env.c.post(f"/v1/sessions/{unrated}/runs", json={}, headers=env.h)).status_code == 202
    env.drain()
    assert "rating" not in with_card["params"] and "rating" not in cap.seen["params"]

    def body(sid):
        rep = dict(data_docs.get_report_by_version(env.db, env.uid, sid, 1).report)
        rep.pop("request_id", None)
        rep["header"] = {**rep["header"], "change_goal": ""}  # only the card carries a goal
        for info in rep["run_info"].values():
            (info.get("span") or {}).pop("seed", None)  # the seed is the session id
        rep.pop("created_at", None)
        rep["header"]["params"].pop("seed", None)
        for info in rep["run_info"].values():
            info.pop("usage", None)
        return rep

    assert body(rated) == body(unrated)


@pytest.mark.parametrize("span", [{"start_turn": 0, "end_turn": 18},
                                 {"start_ms": 0, "end_ms": 180000}])
async def test_caller_span_reaches_worker_and_report(env, span):  # noqa: F811
    cap = Capture()
    swap_eval(env, cap)
    sid = await env.finished(coded_span=span)
    assert cap.seen["params"]["coded_span"] == span
    report = data_docs.get_report_by_version(env.db, env.uid, sid, 1).report
    assert report["header"]["coded_span"] == span
    assert report["run_info"]["miti"]["span"]["mode"] == "explicit"
    for key, value in span.items():
        assert report["run_info"]["miti"]["span"][key] == value
