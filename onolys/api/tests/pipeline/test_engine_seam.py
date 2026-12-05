"""The engine seam. The run passes `seed` (the session id), the optional caller span,
and never a rating: a run with or without a submitted card gives the same report."""

import inspect

import pytest
from helpers.providers import RecordingEvaluation

from onolys_api.pipeline.engine import Evaluation, RealEvaluation
from onolys_api.reports import docs as report_docs
from onolys_api.sessions import docs as sessions_docs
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
    assert sessions_docs.get_session(env.db, env.uid, sid).coded_span is None  # card span is ignored
    assert cap.seen["params"]["coded_span"] is None


async def test_real_adapter_forwards_the_caller_span(monkeypatch):
    from onolys_engine import Engine, RunOptions, Transcript

    seen = {}

    async def run_engine(self, request, options=None):
        seen["request"] = request
        raise RuntimeError("stop")

    monkeypatch.setattr(Engine, "run", run_engine)
    ev = RealEvaluation(llm_factory=lambda preset: object())
    ctx = RunOptions(request_id="r1")
    params = {"coded_span": {"start_turn": 0, "end_turn": 18}, "preset": None, "n_runs": 1}
    with pytest.raises(RuntimeError):
        await ev.run(ctx, Transcript(turns=[]), {"subject": "S1"}, params)
    request = seen["request"]
    assert request.coded_span.model_dump() == params["coded_span"]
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
    r = await env.c.put(
        f"/v1/sessions/{unrated}/rating",
        json={"final": True, "no_rating": True, "card": {"change_goal": with_card["params"]["change_goal"]}}, headers=env.h,
    )
    assert r.status_code in (200, 202), r.text
    env.drain()
    assert "rating" not in with_card["params"] and "rating" not in cap.seen["params"]

    def body(sid):
        rep = dict(report_docs.get_report_by_version(env.db, env.uid, sid, 1).report)
        rep.pop("request_id", None)
        rep["header"] = {**rep["header"], "change_goal": ""}  # only the card carries a goal
        rep.pop("created_at", None)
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
    report = report_docs.get_report_by_version(env.db, env.uid, sid, 1).report
    assert report["header"]["coded_span"] == span
    assert report["run_info"]["miti"]["span"]["mode"] == "explicit"
    for key, value in span.items():
        assert report["run_info"]["miti"]["span"][key] == value
