"""The `run` task, progress, partial failure, versioned reports, `POST /runs`. Stub flow over HTTP, in-memory queue.
"""

import json
import time
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
from helpers.audio import MAGIC, StubTools
from helpers.auth import emulator_token
from helpers.cards import valid_card
from helpers.providers import RecordingEvaluation

from onolys_api.app import create_app
from onolys_api.external.stt.providers import FixtureStt
from onolys_api.factory import Adapters
from onolys_api.pipeline import run as run_pipeline
from onolys_api.rating import docs as rating_docs
from onolys_api.reports import docs as report_docs
from onolys_api.runs import docs as run_docs
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions import lifecycle as sessions_lifecycle
from onolys_api.sessions import publication as sessions_publication
from onolys_api.tasks import runner as tasks_runner
from onolys_api.usage import charge as usage_charge
from onolys_api.usage import docs as usage_docs
from onolys_api.usage import limits as caps
from onolys_api.utils import paths
from onolys_api.utils.errors import AdapterError

pytestmark = pytest.mark.integration
CARD = valid_card()
ROUTES = (
    "cheap: &s {litellm_id: anthropic/x, api_key_env: K}\nmid: *s\nstrong: *s\n"
    "presets:\n  default: {routes: {}}\n  fast: {routes: {}}\n"
)


def spy(monkeypatch):
    """Record every `session_status` progress/step write on any repo, in order."""
    recorded = SimpleNamespace(progress=[], steps=[])

    def spy_write(write):
        def wrapped(txn, sref, stref, uid, fields, status, now):
            if "progress" in status:
                recorded.progress.append(status["progress"])
            if "step" in status:
                recorded.steps.append(status["step"])
            write(txn, sref, stref, uid, fields, status, now)

        return wrapped

    for module in (run_pipeline, sessions_publication):
        monkeypatch.setattr(module, "write_session_in_transaction", spy_write(module.write_session_in_transaction))
    return recorded


class BigEval(RecordingEvaluation):
    async def run(self, *a, **kw):
        out = await super().run(*a, **kw)
        out.report["method"]["limits"] = ["x" * 1000] * 700  # ~700 KB
        return out


class FlakyEval(RecordingEvaluation):
    """First call raises a retryable provider error."""

    async def run(self, *a, **kw):
        if self.calls == 0:
            self.calls += 1
            raise AdapterError("upstream_unavailable")
        return await super().run(*a, **kw)


class Env:
    def __init__(self, app, client, repo, blobs, stt, evaluation) -> None:
        self.app, self.c, self.db, self.blobs = app, client, repo, blobs
        self.stt, self.evaluation = stt, evaluation
        self.uid = f"u{uuid.uuid4().hex[:10]}"
        self.h = {"Authorization": "Bearer " + emulator_token(self.uid)}
        self.hb = {"Authorization": "Bearer " + emulator_token(f"{self.uid}-other")}

    @property
    def q(self):
        return self.app.state.queue

    def drain(self):
        self.q.drain()

    async def new_session(self, title=None, **body):
        uid_h = self.h
        r = await self.c.post("/v1/sessions", json={"title": title, **body}, headers=uid_h)
        sid = r.json()["session"]["id"]
        up = (
            await self.c.post(
                f"/v1/sessions/{sid}/audio",
                json={"content_type": "audio/wav", "size_bytes": len(MAGIC["wav"])},
                headers=uid_h,
            )
        ).json()
        put = await self.c.put(
            up["upload_url"].removeprefix("http://localhost:8000"),
            content=MAGIC["wav"],
            headers=up["required_headers"],
        )
        assert put.status_code == 200
        await self.c.post(f"/v1/sessions/{sid}/audio/complete", headers=uid_h)
        self.drain()
        return sid

    async def start(self, title=None, rate=True, **body):
        """Session through to a running first run (not yet drained)."""
        sid = await self.new_session(title, **body)
        if not rate:
            sessions_docs.update_session(self.db, self.uid, sid, {"change_goal": CARD["change_goal"]})
        await self.c.post(
            f"/v1/sessions/{sid}/speakers/confirm", json={"clinician_speaker": "S1"}, headers=self.h
        )
        if rate:
            await self.c.put(
                f"/v1/sessions/{sid}/rating", json={"final": True, "card": CARD}, headers=self.h
            )
        return sid

    async def finished(self, title=None, **kw):
        sid = await self.start(title, **kw)
        self.drain()
        return sid

    def counters(self):
        uid = self.uid
        u = usage_docs.get_user(self.db, uid)
        return (u.active_runs if u else 0), usage_docs.get_usage(self.db, uid, caps.utc_date()).runs


@pytest.fixture
async def env(settings, blobs, tmp_path, monkeypatch, *, db_factory):
    (tmp_path / "env").mkdir(exist_ok=True)
    routes = tmp_path / "env" / "routes.yaml"
    routes.write_text(ROUTES)
    (tmp_path / "stt_providers.yaml").write_text(
        "providers:\n  base: {provider: p1, model: m1, max_audio_s: 1200}\ndefault: base\nby_language: {}\n"
    )
    repo = db_factory(blobs)
    recorded = spy(monkeypatch)
    stt, ev = FixtureStt(), RecordingEvaluation()
    app = create_app(
        settings.model_copy(update={'extra_presets': ("fast",), 'routes_file': str(routes)}),
        db=repo,
        blobs=blobs,
        audio_tools=StubTools(),
        adapters=Adapters(stt=stt, evaluation=ev),
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        env = Env(app, c, repo, blobs, stt, ev)
        env.progress, env.steps = recorded.progress, recorded.steps
        yield env


def swap_eval(env, evaluation):
    env.app.state.adapters = Adapters(stt=env.stt, evaluation=evaluation)  # read lazily by `run`


async def test_full_stub_flow_reaches_report_ready_with_progress_table(env):
    sid = await env.start()
    s = sessions_docs.get_session(env.db, env.uid, sid)
    assert s.state == "running"
    env.progress.clear()
    env.steps.clear()
    env.drain()

    s = sessions_docs.get_session(env.db, env.uid, sid)
    assert s.state == "report_ready" and s.latest_report_version == 1 and s.error is None
    st = sessions_docs.get_status(env.db, env.uid, sid)
    assert (st.state, st.progress, st.latest_report_version) == ("report_ready", 100, 1)
    p = env.progress
    assert p == sorted(p), "progress never goes backwards"
    # Stage weights: code +40, tips +8, assemble +3 (under the 99 cap), done 100
    assert [45 + 40, 45 + 40 + 8, 45 + 40 + 8 + 3, 100] == [x for x in dict.fromkeys(p) if x >= 70]
    assert {"code", "tips", "assemble"} <= set(env.steps)
    assert not {"compare"} & set(env.steps)

    (run,) = run_docs.list_runs(env.db, env.uid, sid)
    assert run.status == "done" and run.error is None
    assert run.validation.attempts == 1
    assert (run.preset, run.code_version, run.stt.provider) == ("default", "abc123", "p1")
    assert run.rating_id and run.run_info
    assert run.artifacts_prefix
    for name in ("code", "tips"):
        assert env.blobs.exists(paths.artifact_key(artifact_prefix(env, run), name))
    assert env.counters() == (0, 1)  # released once, no refund (the LLM was called)

    r = await env.c.get(f"/v1/sessions/{sid}/reports/1", headers=env.h)
    assert r.status_code == 200
    body = r.json()
    assert body["version"] == 1 and body["run_id"] == run.run_id
    assert body["report_schema_version"] == body["report"]["schema_version"]
    assert body["report"]["header"]["preset"] == "default"
    assert body["report"]["header"]["code_version"] == "abc123"


async def test_a_ready_report_is_final_post_runs_is_refused(env):
    sid = await env.finished()
    v1 = (await env.c.get(f"/v1/sessions/{sid}/reports/1", headers=env.h)).json()
    r = await env.c.post(f"/v1/sessions/{sid}/runs", json={"preset": "fast"}, headers=env.h)
    assert r.status_code == 409 and r.json()["details"][0]["code"] == "rating_final"
    assert sessions_docs.get_session(env.db, env.uid, sid).state == "report_ready"
    assert (await env.c.get(f"/v1/sessions/{sid}/reports/1", headers=env.h)).json() == v1
    assert (await env.c.get(f"/v1/sessions/{sid}/reports/2", headers=env.h)).status_code == 404
    assert len(run_docs.list_runs(env.db, env.uid, sid)) == 1 and env.counters() == (0, 1)
    lst = (await env.c.get(f"/v1/sessions/{sid}/reports", headers=env.h)).json()
    assert [(x["version"], x["run_id"]) for x in lst["items"]] == [(1, v1["run_id"])]
    assert {"version", "report_id", "run_id", "created_at"} <= set(lst["items"][0])
    one = (await env.c.get(f"/v1/runs/{v1['run_id']}", headers=env.h)).json()
    assert (one["status"], one["n_runs"], one["code_version"]) == ("done", 1, "abc123")
    assert one["stt"]["provider"] == "p1" and one["rating_id"] and one["run_info"]


async def test_run_without_a_rating_publishes_a_report(env):
    sid = await env.start(rate=False)
    assert sessions_docs.get_session(env.db, env.uid, sid).state == "awaiting_input"
    r = await env.c.post(f"/v1/sessions/{sid}/runs", json={}, headers=env.h)
    assert r.status_code == 202
    env.drain()
    rep = report_docs.get_report_by_version(env.db, env.uid, sid, 1).report
    assert len(rep["scorecard"]) == 14 and rep["method"]["limits"]
    assert run_docs.get_run(env.db, env.uid, sid, r.json()["run_id"]).rating_id is None


async def test_code_failure_fails_run_and_session_and_refunds_the_system_failure(env):
    sid = await env.finished("[fail:code]")
    s = sessions_docs.get_session(env.db, env.uid, sid)
    assert s.state == "failed" and s.error.code and s.latest_report_version is None
    st = sessions_docs.get_status(env.db, env.uid, sid)
    assert st.state == "failed" and st.error_code == s.error.code and st.progress == 85
    (run,) = run_docs.list_runs(env.db, env.uid, sid)
    assert run.status == "failed" and run.error == s.error.code
    assert report_docs.list_reports(env.db, env.uid, sid) == []
    assert env.counters() == (0, 0)  # system failure after the LLM call: slot and unit refunded
    assert (await env.c.get(f"/v1/sessions/{sid}/reports/1", headers=env.h)).status_code == 404


async def test_failed_run_and_refund_roll_back_together(env, monkeypatch):
    sid = await env.start("[fail:code]")
    runner = env.app.state.runner
    payload = env.q.pending.pop()
    release = usage_charge.release_run_in_transaction

    def fail_before_commit(*args, **kwargs):
        release(*args, **kwargs)
        raise RuntimeError("Firestore write did not commit")

    with monkeypatch.context() as patch:
        patch.setattr(usage_charge, "release_run_in_transaction", fail_before_commit)
        with pytest.raises(RuntimeError, match="did not commit"):
            runner.handle(payload)

    (run,) = run_docs.list_runs(env.db, env.uid, sid)
    assert run.status == "running" and not run.released and env.counters() == (1, 1)
    assert sessions_docs.get_session(env.db, env.uid, sid).state == "running"
    assert sessions_docs.get_status(env.db, env.uid, sid).state == "running"

    monkeypatch.setattr(runner, "clock", lambda: run.started + timedelta(hours=1))
    assert runner.handle(payload).outcome == "failed"
    (run,) = run_docs.list_runs(env.db, env.uid, sid)
    assert run.status == "failed" and run.released and env.counters() == (0, 0)


async def test_try_again_after_a_failure_reuses_transcript_and_stored_rating(env):
    sid = await env.finished("[fail:code]")
    rating_id = rating_docs.latest_rating(env.db, env.uid, sid).id

    # the stub title still says fail:code: swap in an evaluation that ignores it
    class Ok(RecordingEvaluation):
        async def run(self, ctx, transcript, speaker_map, params, progress_cb=None):
            return await super().run(
                ctx, transcript, speaker_map, {**params, "stub_hint": "ok"}, progress_cb
            )

    swap_eval(env, Ok())
    (first,) = run_docs.list_runs(env.db, env.uid, sid)
    # the stub's `[fail:code]` is a permanent failure (no retry): make it the transient kind
    sessions_docs.update_session(env.db,
        env.uid, sid, {"error": {"code": "upstream_unavailable", "step": "run", "kind": "transient"}}
    )
    # the retry re-runs the SAME submission (the failed run's preset / n_runs), one capped path
    r = await env.c.post(f"/v1/sessions/{sid}/retry", headers=env.h)
    assert r.status_code == 202
    assert sessions_docs.get_session(env.db, env.uid, sid).retry_count == 1
    assert env.counters() == (1, first.n_runs)  # the retry takes a fresh unit
    assert sessions_docs.get_status(env.db, env.uid, sid).progress == 45  # a retry restarts at 45
    env.drain()
    assert sessions_docs.get_session(env.db, env.uid, sid).state == "report_ready"
    assert sessions_docs.get_session(env.db, env.uid, sid).latest_report_version == 1
    assert env.stt.submits == 1  # the transcript is reused, Stt not called again
    run = run_docs.get_run(env.db, env.uid, sid, r.json()["run_id"])
    assert run.rating_id == rating_id  # the same submission
    assert (run.preset, run.n_runs) == (first.preset, first.n_runs)
    rep = report_docs.get_report_by_version(env.db, env.uid, sid, 1).report
    assert rep["header"]["preset"] == first.preset != "fast"
    assert env.counters() == (0, first.n_runs)  # the failed run was refunded; only the retry counts


async def test_tips_failure_ships_report_with_warning(env):
    sid = await env.finished("[fail:tips]")
    assert sessions_docs.get_session(env.db, env.uid, sid).state == "report_ready"
    rep = report_docs.get_report_by_version(env.db, env.uid, sid, 1).report
    assert rep["tips"] == [] and "tips_failed" in {w["code"] for w in rep["warnings"]}


class TipsEval(RecordingEvaluation):
    """Stores a report holding `count` ranked tips, as the engine does when it keeps seven."""

    def __init__(self, count: int):
        super().__init__()
        self.count = count

    async def run(self, *a, **kw):
        out = await super().run(*a, **kw)
        template = out.report["tips"][0]
        out.report["tips"] = [{**template, "rank": i} for i in range(1, self.count + 1)]
        out.artifacts["tips"] = {"kept": self.count}
        return out


@pytest.mark.parametrize("stored, served", [(7, 3), (3, 3), (2, 2), (0, 0)])
async def test_report_serves_first_show_tips_in_rank_order(env, stored, served):
    swap_eval(env, TipsEval(stored))
    sid = await env.finished()
    doc = report_docs.get_report_by_version(env.db, env.uid, sid, 1)
    assert [t["rank"] for t in doc.report["tips"]] == list(range(1, stored + 1))  # storage keeps all
    r = await env.c.get(f"/v1/sessions/{sid}/reports/1", headers=env.h)
    assert r.status_code == 200, r.text
    assert [t["rank"] for t in r.json()["report"]["tips"]] == list(range(1, served + 1))
    # trimmed at serve time only: the stored doc and artifact still hold every tip
    assert len(report_docs.get_report_by_version(env.db, env.uid, sid, 1).report["tips"]) == stored
    (run,) = run_docs.list_runs(env.db, env.uid, sid)
    key = paths.artifact_key(artifact_prefix(env, run), "tips")
    assert json.loads(env.blobs.get_bytes(key)) == {"kept": stored}


async def test_report_over_500kb_is_served_unchanged_from_gcs(env):
    swap_eval(env, BigEval())
    sid = await env.finished()
    doc = report_docs.get_report_by_version(env.db, env.uid, sid, 1, resolve=False)
    assert doc.pointer is not None and doc.report is None and doc.pointer.size_bytes > 500 * 1024
    assert env.blobs.exists(doc.pointer.key)
    served = (await env.c.get(f"/v1/sessions/{sid}/reports/1", headers=env.h)).json()["report"]
    assert served == json.loads(env.blobs.get_bytes(doc.pointer.key))
    assert len(served["method"]["limits"]) == 700


async def test_retried_run_reruns_everything_and_yields_one_report(env):
    flaky = FlakyEval()
    swap_eval(env, flaky)
    sid = await env.finished()
    assert flaky.calls == 2  # first attempt failed (retryable), the retry ran again
    assert len(report_docs.list_reports(env.db, env.uid, sid)) == 1
    (run,) = run_docs.list_runs(env.db, env.uid, sid)
    assert run.status == "done" and run.attempts == 2
    assert sessions_docs.get_session(env.db, env.uid, sid).state == "report_ready"
    assert env.counters() == (0, 1)


async def test_retryable_failure_on_last_attempt_fails_and_releases_once(env):
    class AlwaysDown(RecordingEvaluation):
        async def run(self, *a, **kw):
            raise AdapterError("upstream_unavailable")

    swap_eval(env, AlwaysDown())
    sid = await env.finished()
    s = sessions_docs.get_session(env.db, env.uid, sid)
    assert s.state == "failed" and s.error.code == "upstream_unavailable"
    assert env.counters()[0] == 0


@pytest.mark.parametrize("missing", ["schema_version", "run_info"])
async def test_malformed_evaluation_fails_without_publishing_and_refunds(env, missing):
    class MalformedEval(RecordingEvaluation):
        async def run(self, *args, **kwargs):
            out = await super().run(*args, **kwargs)
            if missing == "schema_version":
                del out.report["schema_version"]
            else:
                out.run_info.clear()
            return out

    swap_eval(env, MalformedEval())
    sid = await env.finished()
    session = sessions_docs.get_session(env.db, env.uid, sid)
    (run,) = run_docs.list_runs(env.db, env.uid, sid)
    assert session.state == "failed" and session.error.code == "output_invalid"
    assert run.status == "failed" and run.attempts == 1 and run.released
    assert report_docs.list_reports(env.db, env.uid, sid) == []
    assert env.counters() == (0, 0)


async def test_retry_within_the_task_refunds_once_never_twice(env):
    """Attempt 1 calls the evaluation and fails retryably; attempt 2 then dies before calling it.
    Both are system failures: the unit is refunded exactly once (owner decision)."""

    class SpendThenBreak(RecordingEvaluation):
        async def run(self, *a, **kw):
            run_docs.update_run(env.db, env.uid, sid, sessions_docs.get_session(env.db, env.uid, sid).first_run_id, {"clinician_speaker": ""})
            raise AdapterError("upstream_unavailable")

    swap_eval(env, SpendThenBreak())
    sid = await env.start()
    env.drain()
    s = sessions_docs.get_session(env.db, env.uid, sid)
    assert s.state == "failed" and s.error.code == "internal_error"
    (run,) = run_docs.list_runs(env.db, env.uid, sid)
    assert run.llm_started is True and run.released is True
    assert env.counters() == (0, 0)  # refunded once (a double refund would clamp or go negative)
    for _ in range(2):  # a redelivered release is a no-op
        usage_charge.release_once(env.db, env.uid, sid, run.run_id, True, run.cap_date)
    assert env.counters() == (0, 0)


async def test_each_run_stage_resets_stage_started_at(env, monkeypatch):
    """Web interpolates from `stage_started_at`: tips must start its own clock, not count from run start."""
    from onolys_api.pipeline import run as run_mod
    from onolys_api.sessions.state import progress_next

    clock = [time.time()]
    monkeypatch.setattr(run_mod, "utcnow", lambda: datetime.fromtimestamp(clock[0], UTC))
    seen = {}

    class Timed(RecordingEvaluation):
        async def run(self, ctx, transcript, speaker_map, params, progress_cb=None):
            def cb(stage, status):
                clock[0] += 50
                progress_cb(stage, status)
                if status == "started":
                    seen[stage] = sessions_docs.get_status(env.db, env.uid, sid)

            return await super().run(ctx, transcript, speaker_map, params, cb)

    swap_eval(env, Timed())
    sid = await env.start()
    env.drain()
    code, tips = seen["code"], seen["tips"]
    assert tips.stage_started_at > code.stage_started_at
    # pct from the tips clock (t=0) is the tips base, not ~92 as with the run-start clock
    assert tips.progress == 85 and progress_next("running", "tips") == 93
    assert (tips.stage_started_at - code.stage_started_at).total_seconds() >= 50


class Capture(RecordingEvaluation):
    async def run(self, ctx, transcript, speaker_map, params, progress_cb=None):
        self.seen = {"ctx": ctx, "params": params, "map": speaker_map}
        return await super().run(ctx, transcript, speaker_map, params, progress_cb)


async def test_evaluation_gets_language_deadline_and_whole_session_span_without_rating(env):
    cap = Capture()
    swap_eval(env, cap)
    sid = await env.finished()
    assert set(cap.seen["params"]) == {
        "change_goal", "coded_span", "language", "n_runs", "preset", "code_version",
        "stt_run", "stub_hint",
    }
    assert cap.seen["params"]["coded_span"] is None and "rating" not in cap.seen["params"]
    sess = sessions_docs.get_session(env.db, env.uid, sid)
    tr = sessions_docs.get_transcript(env.db, env.uid, sid, "current").transcript
    assert cap.seen["params"]["language"] == (tr.language or sess.language)
    assert cap.seen["params"]["stt_run"] == sess.stt.run.model_dump()
    report_id = report_docs.list_reports(env.db, env.uid, sid)[0].id
    report = report_docs.get_report(env.db, env.uid, sid, report_id).report
    assert report["header"]["stt"] == sess.stt.run.model_dump()
    assert cap.seen["map"] == {"subject": "S1"}
    left = cap.seen["ctx"].deadline - time.monotonic()
    assert 0 < left <= 600  # derived from the task's remaining time, not unbounded


async def test_run_without_a_usable_rating_still_runs(env):
    cap = Capture()
    swap_eval(env, cap)
    sid = await env.start(rate=False)  # never rated: run has no rating_id
    assert (await env.c.post(f"/v1/sessions/{sid}/runs", json={}, headers=env.h)).status_code == 202
    env.drain()
    # a final "no rating" revision: the run keeps its rating_id (history only)
    sid2 = await env.start(rate=False)
    r = await env.c.put(
        f"/v1/sessions/{sid2}/rating",
        json={"final": True, "no_rating": True, "card": {"change_goal": "g"}},
        headers=env.h,
    )
    assert r.status_code in (200, 202)
    env.drain()
    (run2,) = run_docs.list_runs(env.db, env.uid, sid2)
    assert run2.rating_id and run2.status == "done"


async def test_slot_is_kept_while_a_retry_is_pending_and_released_after(env):
    seen = {}

    class DownOnce(RecordingEvaluation):
        async def run(self, *a, **kw):
            if self.calls == 0:
                self.calls += 1
                raise AdapterError("upstream_unavailable")
            (run,) = run_docs.list_runs(env.db, env.uid, sid)
            seen["released"], seen["counters"] = run.released, env.counters()
            return await super().run(*a, **kw)

    swap_eval(env, DownOnce())
    sid = await env.start()
    env.drain()
    assert seen == {"released": False, "counters": (1, 1)}  # attempt 1 left it held
    assert env.counters() == (0, 1)


async def test_publish_failure_leaves_no_visible_report_and_the_retry_publishes(monkeypatch, env):
    ev = Capture()
    swap_eval(env, ev)
    orig, boom = sessions_publication.publish_report, []

    def publish_report(attempt, *a, **kw):
        if not boom:  # the worker dies before the publication commits
            boom.append(1)
            raise AdapterError("upstream_unavailable")
        assert report_docs.list_reports(env.db, attempt.uid, attempt.sid) == []
        return orig(attempt, *a, **kw)

    monkeypatch.setattr(sessions_publication, "publish_report", publish_report)
    sid = await env.finished()
    assert ev.calls == 2  # nothing was committed, so the retry evaluates again
    assert len(report_docs.list_reports(env.db, env.uid, sid)) == 1
    s = sessions_docs.get_session(env.db, env.uid, sid)
    assert s.state == "report_ready" and s.latest_report_version == 1
    (run,) = run_docs.list_runs(env.db, env.uid, sid)
    assert run.stage is None and run.status == "done" and env.counters() == (0, 1)


async def test_redelivered_run_task_is_a_noop(env):
    sid = await env.finished()
    (run,) = run_docs.list_runs(env.db, env.uid, sid)
    from onolys_api.external.cloud_tasks.queue import TaskPayload

    res = env.app.state.runner.handle(
        TaskPayload(kind="run", uid=env.uid, sid=sid, run_id=run.run_id)
    )
    assert res.outcome == "duplicate"
    assert len(report_docs.list_reports(env.db, env.uid, sid)) == 1 and env.counters() == (0, 1)


async def test_bad_file_failure_is_not_refunded_after_the_llm_call(env):
    class BadFile(RecordingEvaluation):
        async def run(self, *a, **kw):
            raise AdapterError("no_speech")

    swap_eval(env, BadFile())
    sid = await env.finished()
    s = sessions_docs.get_session(env.db, env.uid, sid)
    assert s.state == "failed" and s.error.code == "no_speech"
    assert env.counters() == (0, 1)  # user-side failure: the unit stays spent


async def test_failure_before_the_llm_is_refunded(env):
    sid = await env.start()
    # break an input the handler needs before it calls the evaluation
    run_docs.update_run(env.db, env.uid, sid, sessions_docs.get_session(env.db, env.uid, sid).first_run_id, {"clinician_speaker": ""})
    env.drain()
    assert sessions_docs.get_session(env.db, env.uid, sid).state == "failed"
    assert env.counters() == (0, 0)  # refunded: runs back to 0, slot freed


async def test_post_runs_state_and_input_checks(env):
    sid = await env.new_session()
    r = await env.c.post(f"/v1/sessions/{sid}/runs", json={}, headers=env.h)
    assert r.status_code == 409  # speaker not confirmed yet
    sid2 = await env.start()  # running
    r = await env.c.post(f"/v1/sessions/{sid2}/runs", json={}, headers=env.h)
    assert r.status_code == 409 and r.json()["details"][0]["code"] == "invalid_state"
    fresh = (await env.c.post("/v1/sessions", json={}, headers=env.h)).json()["session"]["id"]
    assert (
        await env.c.post(f"/v1/sessions/{fresh}/runs", json={}, headers=env.h)
    ).status_code == 409
    done = await env.finished()  # a ready report is final
    r = await env.c.post(f"/v1/sessions/{done}/runs", json={}, headers=env.h)
    assert r.status_code == 409 and r.json()["details"][0]["code"] == "rating_final"
    for bad in ({"n_runs": 0}, {"n_runs": 6}, {"preset": "nope"}):
        sid3 = await env.start(rate=False)
        r = await env.c.post(f"/v1/sessions/{sid3}/runs", json=bad, headers=env.h)
        assert r.status_code == 422, bad


async def test_post_runs_cap_429_and_releases(env):
    sid = await env.start(rate=False)
    env.app.state.settings = env.app.state.settings.model_copy(update={'session_cap_day': 0})
    r = await env.c.post(f"/v1/sessions/{sid}/runs", json={}, headers=env.h)
    assert r.status_code == 429 and r.json()["details"][0]["code"] == "daily_cap_reached"
    assert sessions_docs.get_session(env.db, env.uid, sid).state == "awaiting_input"
    assert run_docs.list_runs(env.db, env.uid, sid) == [] and env.counters() == (0, 0)


async def test_cap_held_first_run_starts_with_post_runs(env):
    env.app.state.settings = env.app.state.settings.model_copy(update={'session_cap_day': 0})
    sid = await env.start()
    s = sessions_docs.get_session(env.db, env.uid, sid)
    assert s.state == "awaiting_input" and s.error.code == "daily_cap_reached"
    env.app.state.settings = env.app.state.settings.model_copy(update={'session_cap_day': 20})
    r = await env.c.post(f"/v1/sessions/{sid}/runs", json={}, headers=env.h)
    assert r.status_code == 202
    s = sessions_docs.get_session(env.db, env.uid, sid)
    assert s.state == "running" and s.error is None and s.first_run_id == r.json()["run_id"]
    env.drain()
    assert sessions_docs.get_session(env.db, env.uid, sid).state == "report_ready"


async def test_run_and_report_reads_are_owner_scoped(env):
    sid = await env.finished()
    (run,) = run_docs.list_runs(env.db, env.uid, sid)
    for path in (
        f"/v1/sessions/{sid}/runs",
        f"/v1/runs/{run.run_id}",
        f"/v1/sessions/{sid}/reports",
        f"/v1/sessions/{sid}/reports/1",
    ):
        assert (await env.c.get(path, headers=env.hb)).status_code == 404, path
    assert (
        await env.c.post(f"/v1/sessions/{sid}/runs", json={}, headers=env.hb)
    ).status_code == 404
    assert (await env.c.get("/v1/runs/" + "0" * 32, headers=env.h)).status_code == 404


async def test_no_report_text_in_session_status(env):
    sid = await env.finished()
    st = sessions_docs.get_status(env.db, env.uid, sid).model_dump(mode="json")
    assert set(st) <= {
        "id", "uid", "state", "step", "progress", "error_code", "error_kind", "retries_left",
        "counted", "latest_report_version", "updated_at", "expire_at", "transcript_ready", "speaker_confirmed", "rating_submitted", "has_rating",
        "started_at", "stage_started_at", "waited_ms", "audio_s", "progress_next", "stage_expected_s",
    }  # fmt: skip
    for k in ("started_at", "stage_started_at", "waited_ms", "audio_s", "progress_next", "stage_expected_s"):  # numbers and timestamps only: no text
        assert st[k] is None or isinstance(st[k], (int, float)) or st[k][:2] == "20", k


# ---- `counted` on the failed session, interview never counted ----------


class AlwaysDown(RecordingEvaluation):
    async def run(self, *a, **kw):
        raise AdapterError("upstream_unavailable")


async def test_transient_run_failure_refunds_and_is_not_counted(env):
    swap_eval(env, AlwaysDown())
    sid = await env.finished()
    s = sessions_docs.get_session(env.db, env.uid, sid)
    assert s.state == "failed" and s.error.kind == "transient" and s.error.counted is False
    assert sessions_docs.get_status(env.db, env.uid, sid).counted is False
    assert env.counters() == (0, 0)


async def test_permanent_internal_run_failure_refunds_and_is_not_counted(env):
    sid = await env.start()
    run_docs.update_run(env.db, env.uid, sid, sessions_docs.get_session(env.db, env.uid, sid).first_run_id, {"clinician_speaker": ""})  # internal_error, no LLM
    env.drain()
    s = sessions_docs.get_session(env.db, env.uid, sid)
    assert s.error.kind == "permanent_internal" and s.error.counted is False
    assert env.counters() == (0, 0)


async def test_user_file_failure_after_llm_keeps_the_unit_and_is_counted(env):
    class BadFile(RecordingEvaluation):
        async def run(self, *a, **kw):
            raise AdapterError("no_speech")

    swap_eval(env, BadFile())
    sid = await env.finished()
    s = sessions_docs.get_session(env.db, env.uid, sid)
    assert s.error.kind == "user_file" and s.error.counted is True
    assert sessions_docs.get_status(env.db, env.uid, sid).counted is True
    assert env.counters() == (0, 1)


async def _interview_session(env):
    sid = await env.new_session()
    sessions_docs.update_session(env.db, env.uid, sid, {"interview_id": "iv1"})
    await env.c.post(
        f"/v1/sessions/{sid}/speakers/confirm", json={"clinician_speaker": "S1"}, headers=env.h
    )
    await env.c.put(
        f"/v1/sessions/{sid}/rating", json={"final": True, "card": CARD}, headers=env.h
    )
    return sid


async def test_interview_first_run_success_is_never_counted(env):
    sid = await _interview_session(env)
    (run,) = run_docs.list_runs(env.db, env.uid, sid)
    assert run.counted is False and env.counters() == (1, 0)
    env.drain()
    assert sessions_docs.get_session(env.db, env.uid, sid).state == "report_ready"
    assert env.counters() == (0, 0)


async def test_interview_first_run_failure_is_never_counted(env):
    class BadFile(RecordingEvaluation):
        async def run(self, *a, **kw):
            raise AdapterError("no_speech")  # user_file after the LLM: would be counted otherwise

    swap_eval(env, BadFile())
    sid = await _interview_session(env)
    env.drain()
    s = sessions_docs.get_session(env.db, env.uid, sid)
    assert s.state == "failed" and s.error.counted is False
    assert env.counters() == (0, 0)


async def test_cancel_during_artifact_staging_publishes_no_report(env, monkeypatch):
    from onolys_api.usage.limits import LimitDefaults

    sid = await env.start()
    (run,) = run_docs.list_runs(env.db, env.uid, sid)
    prefix = paths.run_prefix(env.uid, sid, run.run_id)
    put = env.blobs.put_bytes

    def late_cancel(key, data, content_type):
        put(key, data, content_type)
        if key.startswith(prefix) and key.endswith("code.json"):
            sessions_lifecycle.cancel_session(env.db, env.uid, sid, caps.utc_date(), LimitDefaults(10, 5))

    monkeypatch.setattr(env.blobs, "put_bytes", late_cancel)
    env.drain()
    assert report_docs.list_reports(env.db, env.uid, sid) == []
    assert env.blobs.list_keys(prefix) == []
    s = sessions_docs.get_session(env.db, env.uid, sid)
    assert s.state == "cancelled" and s.latest_report_version is None
    assert env.counters() == (0, 1)


def artifact_prefix(env, run):
    return run.artifacts_prefix.removeprefix(env.blobs.uri(""))


async def test_late_publication_cleans_only_losing_report_and_artifacts(env, monkeypatch, caplog):
    class DistinctReports(BigEval):
        async def run(self, *a, **kw):
            out = await super().run(*a, **kw)
            out.report["method"]["limits"].append(f"attempt {self.calls}")
            out.artifacts["code"] = {"attempt": self.calls}
            return out

    swap_eval(env, DistinctReports())
    sid = await env.start()
    runner = env.app.state.runner
    payload = env.q.pending.pop()
    run_prefix = paths.run_prefix(env.uid, sid, payload.run_id)
    put = env.blobs.put_bytes
    initial_time = runner.clock()
    newer = []

    def publish_winner_before_loser_finishes_staging(key, data, content_type):
        put(key, data, content_type)
        if key.startswith(run_prefix) and not newer:
            newer.append(None)
            monkeypatch.setattr(runner, "clock", lambda: initial_time + timedelta(hours=1))
            newer[0] = runner.handle(payload)

    monkeypatch.setattr(env.blobs, "put_bytes", publish_winner_before_loser_finishes_staging)
    late = runner.handle(payload)
    assert (late.status_code, late.outcome) == (200, "superseded")
    assert newer[0].outcome == "done"
    (run,) = run_docs.list_runs(env.db, env.uid, sid)
    assert (run.attempts, run.status, run.released, run.unit_kept) == (2, "done", True, True)
    assert env.counters() == (0, 1)
    (listed,) = report_docs.list_reports(env.db, env.uid, sid)
    assert listed.version == 1
    report = report_docs.get_report(env.db, env.uid, sid, run.run_id, resolve=False)
    assert report.pointer is not None
    stored = report_docs.get_report(env.db, env.uid, sid, run.run_id)
    assert stored.report["method"]["limits"][-1] == "attempt 2"
    assert env.blobs.list_keys(f"{env.uid}/{sid}/reports/") == [report.pointer.key]
    prefix = artifact_prefix(env, run)
    assert prefix.startswith(f"{run_prefix}attempts/2-")
    key = paths.artifact_key(prefix, "code")
    assert json.loads(env.blobs.get_bytes(key)) == {"attempt": 2}
    assert env.blobs.list_keys(run_prefix) == [key, paths.artifact_key(prefix, "tips")]
    assert "run_failed" not in caplog.text


@pytest.mark.parametrize("late_effect", ["stage", "progress", "metrics", "failure"])
async def test_reclaimed_attempt_cannot_update_evaluation_state(env, late_effect, caplog):
    from helpers.engine_fixtures import call_record
    from onolys_engine import InputError, MetricsCollector

    class Reclaimed(RecordingEvaluation):
        async def run(self, ctx, transcript, speaker_map, params, progress_cb=None):
            run = run_docs.get_run(env.db, env.uid, sid, payload.run_id)
            claim = tasks_runner.claim_run(
                env.db, env.uid, sid, run.run_id, run.started + timedelta(hours=1), 540,
            )
            assert claim.attempts == 2
            tasks_runner.RunAttempt(env.db, env.uid, sid, run.run_id, 2).update(
                run_info={"metrics": {"newer_attempt": True}},
            )
            if late_effect == "metrics":
                ctx.metrics = MetricsCollector()
                ctx.metrics.records.append(call_record(input_tokens=11, cost_usd=0.02))
            if late_effect in {"metrics", "failure"}:
                raise InputError("fixture failure")
            progress_cb("code", "started" if late_effect == "stage" else "done")
            raise AssertionError("the progress write should have lost the claim")

    swap_eval(env, Reclaimed())
    sid = await env.start()
    payload = env.q.pending.pop()
    before = sessions_docs.get_status(env.db, env.uid, sid)
    result = env.app.state.runner.handle(payload)
    assert (result.status_code, result.outcome) == (200, "superseded")
    run = run_docs.get_run(env.db, env.uid, sid, payload.run_id)
    assert run.status == "running" and run.run_info == {"metrics": {"newer_attempt": True}}
    assert sessions_docs.get_status(env.db, env.uid, sid) == before
    assert sessions_docs.get_session(env.db, env.uid, sid).state == "running"
    assert env.counters() == (1, 1)
    assert "run_failed" not in caplog.text


async def test_reclaimed_attempt_cannot_mark_llm_started(env, monkeypatch):
    sid = await env.start()
    payload = env.q.pending.pop()
    read_run = run_docs.get_run

    def reclaim_after_inputs_are_loaded(db, uid, sid, run_id):
        run = read_run(db, uid, sid, run_id)
        claim = tasks_runner.claim_run(db, uid, sid, run_id, run.started + timedelta(hours=1), 540)
        assert claim.attempts == 2
        return run

    monkeypatch.setattr(run_docs, "get_run", reclaim_after_inputs_are_loaded)
    result = env.app.state.runner.handle(payload)
    assert (result.status_code, result.outcome) == (200, "superseded")
    run = read_run(env.db, env.uid, sid, payload.run_id)
    assert run.attempts == 2 and run.llm_started is False and env.evaluation.calls == 0
    assert env.counters() == (1, 1)


async def test_failed_run_persists_completed_call_metrics(env):
    from helpers.engine_fixtures import call_record
    from onolys_engine import InputError, MetricsCollector

    class RecordedFailure(RecordingEvaluation):
        async def run(self, ctx, *args, **kwargs):
            ctx.metrics = MetricsCollector()
            ctx.metrics.records.append(call_record(input_tokens=11, cost_usd=0.02))
            raise InputError("fixture failure")

    swap_eval(env, RecordedFailure())
    sid = await env.start()
    env.drain()
    run = run_docs.list_runs(env.db, env.uid, sid)[0]
    assert run.status == "failed"
    assert run.run_info["metrics"]["records"][0]["input_tokens"] == 11


def raw_doc(env, path, mutate):
    """Corrupt storage without loading a model, including actual missing fields."""
    ref = env.db.client.document(path)
    updated = mutate(ref.get().to_dict())
    if updated is None:
        ref.delete()
    else:
        ref.set(updated)


@pytest.mark.parametrize("fault", [
    "changed_body", "missing_doc", "missing_body", "missing_blob",
    *[f"empty_{f}" for f in ("clinician_speaker", "language", "transcript_sha256")],
    *[f"missing_{f}" for f in ("change_goal", "clinician_speaker", "language", "transcript_sha256")],
    *[f"invalid_{f}" for f in ("change_goal", "clinician_speaker", "language", "transcript_sha256")],
])
async def test_worker_rejects_corrupt_pinned_inputs(env, fault, caplog):
    sid = await env.start()
    run = run_docs.list_runs(env.db, env.uid, sid)[0]
    path = f"sessions/{sid}/transcripts/current"
    if fault in ("changed_body", "missing_doc", "missing_body", "missing_blob"):
        def corrupt(doc):
            if fault == "missing_doc":
                return None
            if fault == "changed_body":
                doc["transcript"]["language"] = "zz"
            else:
                doc["transcript"] = None
                if fault == "missing_blob":
                    doc["pointer"] = {"key": "missing/transcript.json", "uri": "gs://fake-bucket/missing/transcript.json", "size_bytes": 100}
            return doc
    else:
        action, field = fault.split("_", 1)
        path = f"sessions/{sid}/runs/{run.run_id}"
        def corrupt(doc):
            if action == "missing":
                doc.pop(field)
            else:
                doc[field] = "" if action == "empty" else None
            return doc
    raw_doc(env, path, corrupt)
    env.drain()
    session = sessions_docs.get_session(env.db, env.uid, sid)
    assert session.state == "failed" and session.error.code == "internal_error"
    assert session.error.counted is False and env.counters() == (0, 0)
    assert env.evaluation.calls == 0 and report_docs.list_reports(env.db, env.uid, sid) == []
    records = [r.fields for r in caplog.records if getattr(r, "fields", {}).get("reason") == "run_input_mismatch"]
    assert records and all(r["session_id"] == sid and r["run_id"] == run.run_id for r in records)
    stored = []
    raw_doc(env, f"sessions/{sid}/runs/{run.run_id}", lambda d: stored.append(d) or d)
    assert stored[0]["status"] == "failed" and stored[0]["released"] is True
    assert stored[0]["llm_started"] is False


async def test_worker_uses_snapshot_across_session_edits_and_redelivery(env):
    seen = []
    class EditThenRetry(RecordingEvaluation):
        async def run(self, ctx, transcript, speaker_map, params, progress_cb=None):
            seen.append((speaker_map, params.copy()))
            if len(seen) == 1:
                sessions_docs.update_session(env.db, env.uid, sid, {
                    "change_goal": "private changed goal", "clinician_speaker": "S2",
                    "language": "zz", "stt": None,
                })
                raise AdapterError("upstream_unavailable")
            return await super().run(ctx, transcript, speaker_map, params, progress_cb)
    swap_eval(env, EditThenRetry())
    sid = await env.start()
    before = run_docs.list_runs(env.db, env.uid, sid)[0]
    sessions_docs.update_session(env.db, env.uid, sid, {
        "change_goal": "private edit before delivery", "clinician_speaker": "S2",
        "language": "zz", "stt": None,
    })
    env.drain()
    after = run_docs.get_run(env.db, env.uid, sid, before.run_id)
    assert after.attempts == 2 and after.status == "done"
    assert len(seen) == 2 and seen[0] == seen[1]
    assert seen[1][0] == {"subject": before.clinician_speaker}
    assert seen[1][1]["change_goal"] == before.change_goal
    assert seen[1][1]["language"] == before.language
    assert seen[1][1]["stt_run"] == before.stt.run.model_dump()
    assert len(report_docs.list_reports(env.db, env.uid, sid)) == 1
    from onolys_api.external.cloud_tasks.queue import TaskPayload
    result = env.app.state.runner.handle(TaskPayload(kind="run", uid=env.uid, sid=sid, run_id=before.run_id))
    assert result.outcome == "duplicate" and len(seen) == 2


async def test_run_views_keep_populated_input_snapshot_private(env):
    from onolys_api.routes.runs import RunView, _view

    # Use the real start transaction, then inspect the persisted populated inputs
    # so an empty placeholder cannot make the privacy assertions pass vacuously.
    sid = await env.new_session()
    rating = await env.c.put(
        f"/v1/sessions/{sid}/rating", json={"final": True, "card": CARD}, headers=env.h,
    )
    assert rating.status_code == 202
    confirmed = await env.c.post(
        f"/v1/sessions/{sid}/speakers/confirm", json={"clinician_speaker": "S1"}, headers=env.h,
    )
    assert confirmed.status_code == 202
    (run,) = run_docs.list_runs(env.db, env.uid, sid)
    private = {"change_goal", "clinician_speaker", "language", "transcript_sha256"}
    assert private <= run.model_dump().keys()
    assert run.clinician_speaker == "S1"
    assert run.language and len(run.transcript_sha256) == 64
    assert run.change_goal == CARD["change_goal"]
    assert all(run.model_dump()[key] for key in private)
    assert private.isdisjoint(RunView.model_fields)
    projected = _view(run).model_dump(mode="json")
    assert private.isdisjoint(projected)

    for path, listed in (
        (f"/v1/sessions/{sid}/runs", True),
        (f"/v1/runs/{run.run_id}", False),
    ):
        response = await env.c.get(path, headers=env.h)
        assert response.status_code == 200
        items = response.json()["items"] if listed else [response.json()]
        assert items == [projected]
        assert all(private.isdisjoint(item) for item in items)
