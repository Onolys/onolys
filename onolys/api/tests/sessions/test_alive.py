"""Workers stop on cancel.

`alive.ensure_active` raises `Cancelled` on a `cancelled` session (purging nothing); the runner
answers 200 `cancelled` and never writes `failed` over `cancelled`; data is kept.
"""

from datetime import UTC, datetime, timedelta

import pytest
from helpers.audio import OK, DeletingTools, StubTools, alice_headers, tiny_wav
from helpers.providers import RecordingEvaluation
from helpers.transcription import UID, Env, fixture_stt, make_env  # noqa: F401  (fixture)
from helpers.upload_requests import drain_until_task, submit_goal
from pipeline.test_run import env  # noqa: F401  (fixture)

from onolys_api.app import create_app
from onolys_api.external.cloud_tasks.queue import InProcessQueue, TaskPayload
from onolys_api.external.firestore.store import NotFoundError
from onolys_api.reports import docs as report_docs
from onolys_api.runs import docs as run_docs
from onolys_api.sessions import deletion as sessions_deletion
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions import lifecycle as sessions_lifecycle
from onolys_api.sessions.lifecycle import ensure_active
from onolys_api.sessions.models import SessionDoc, SessionStatusDoc
from onolys_api.sessions.state import advance
from onolys_api.sessions.sweep import settle_if_stale
from onolys_api.tasks.errors import Cancelled, PermanentError, RetryableError
from onolys_api.tasks.handlers import HANDLER_SPECS, task_name
from onolys_api.tasks.runner import TaskRunner
from onolys_api.usage.limits import LimitDefaults
from onolys_api.utils.config import Settings
from onolys_api.utils.error_codes import ErrorCode

pytestmark = pytest.mark.integration
D = LimitDefaults(eval_month=10, interview_month=5)
SID = "s1"


def cancel(repo, uid, sid):
    return sessions_lifecycle.cancel_session(repo, uid, sid)


# ---- ensure_active / runner ----


def _unit_repo(blobs, state="validating", *, db_factory):
    repo = db_factory(blobs)
    now = datetime.now(UTC)
    sessions_docs.create_session(repo,
        UID, SID, SessionDoc(uid=UID, state=state, created_at=now, updated_at=now),
        SessionStatusDoc(uid=UID, state=state, updated_at=now),
    )  # fmt: skip
    return repo


def test_ensure_active_raises_cancelled_and_purges_nothing(blobs, *, db_factory):
    repo = _unit_repo(blobs, db_factory=db_factory)
    blobs.put_bytes(f"{UID}/{SID}/audio/original.wav", b"x")
    blobs.put_bytes(f"uploads/{UID}/{SID}/u1", b"y")
    cancel(repo, UID, SID)
    with pytest.raises(Cancelled):
        ensure_active(repo, blobs, UID, SID)
    assert blobs.exists(f"{UID}/{SID}/audio/original.wav") and blobs.exists(
        f"uploads/{UID}/{SID}/u1"
    )


def test_ensure_active_deleting_still_purges(blobs, *, db_factory):
    repo = _unit_repo(blobs, db_factory=db_factory)
    blobs.put_bytes(f"{UID}/{SID}/audio/original.wav", b"x")
    sessions_docs.update_session(repo, UID, SID, {"state": "deleting"})
    with pytest.raises(NotFoundError):
        ensure_active(repo, blobs, UID, SID)
    assert not blobs.exists(f"{UID}/{SID}/audio/original.wav")


def test_ensure_active_live_session_is_silent(blobs, *, db_factory):
    ensure_active(_unit_repo(blobs, db_factory=db_factory), blobs, UID, SID)


def _runner(repo, fn):
    runner = TaskRunner(
        repo,
        InProcessQueue(task_name_fn=task_name),
        handlers={"validate": HANDLER_SPECS["validate"].bind(fn)},
        advance=advance,
    )
    return runner


P = TaskPayload(kind="validate", uid=UID, sid=SID)


def test_runner_cancelled_is_200_cancelled_with_no_failure(blobs, *, db_factory):
    repo = _unit_repo(blobs, db_factory=db_factory)

    def fn(ctx):
        cancel(repo, UID, SID)
        raise Cancelled()

    r = _runner(repo, fn).handle(P)
    assert (r.status_code, r.outcome) == (200, "cancelled")
    s = sessions_docs.get_session(repo, UID, SID)
    assert s.state == "cancelled" and s.error is None and s.steps["validate"].status != "failed"


def test_backstop_catch_all_answers_cancelled_not_failed(blobs, *, db_factory):
    repo = _unit_repo(blobs, db_factory=db_factory)

    def fn(ctx):  # e.g. `advance` raising invalid_state after a cancel
        cancel(repo, UID, SID)
        raise RuntimeError("boom")

    r = _runner(repo, fn).handle(P, retry_count=2)
    assert (r.status_code, r.outcome) == (200, "cancelled")
    s = sessions_docs.get_session(repo, UID, SID)
    assert s.state == "cancelled" and s.error is None and s.steps["validate"].status != "failed"
    assert sessions_docs.get_status(repo, UID, SID).state == "cancelled"


def test_fail_never_overwrites_cancelled(blobs, *, db_factory):
    repo = _unit_repo(blobs, db_factory=db_factory)

    def fn(ctx):
        cancel(repo, UID, SID)
        raise PermanentError(ErrorCode.TRANSCRIPTION_FAILED)

    r = _runner(repo, fn).handle(P)
    assert r.status_code == 200
    s = sessions_docs.get_session(repo, UID, SID)
    assert s.state == "cancelled" and s.error is None and s.steps["validate"].status != "failed"
    assert sessions_docs.get_status(repo, UID, SID).state == "cancelled"


def test_retryable_error_after_cancel_answers_cancelled_not_pending(blobs, *, db_factory):
    repo = _unit_repo(blobs, db_factory=db_factory)

    def fn(ctx):
        cancel(repo, UID, SID)
        raise RetryableError(ErrorCode.UPSTREAM_UNAVAILABLE)

    r = _runner(repo, fn).handle(P, retry_count=0)
    assert (r.status_code, r.outcome) == (200, "cancelled")
    s = sessions_docs.get_session(repo, UID, SID)
    assert s.state == "cancelled" and s.error is None
    assert s.steps["validate"].status not in ("pending", "failed")
    assert sessions_docs.get_status(repo, UID, SID).state == "cancelled"


def test_cancelled_is_an_engine_abort():
    from onolys_engine import RunAborted

    assert issubclass(Cancelled, RunAborted)


async def test_cancel_stops_a_run_whose_engine_swallows_callback_errors(env):  # noqa: F811
    """Mirrors miti `_emit`: it catches every Exception from the callback except RunAborted."""
    from onolys_engine import RunAborted

    from onolys_api.factory import Adapters

    class Swallowing(RecordingEvaluation):
        async def run(self, ctx, transcript, speaker_map, params, progress_cb=None):
            def cb(stage, status):
                if progress_cb is None:
                    return
                try:
                    progress_cb(stage, status)
                except RunAborted:
                    raise
                except Exception:  # noqa: BLE001
                    pass
                if stage == "code" and status == "started":
                    cancel(env.db, env.uid, holder["sid"])

            return await super().run(ctx, transcript, speaker_map, params, cb)

    holder = {}
    env.app.state.adapters = Adapters(stt=env.stt, evaluation=Swallowing())
    sid = holder["sid"] = await env.start()
    env.drain()
    s = sessions_docs.get_session(env.db, env.uid, sid)
    assert s.state == "cancelled" and report_docs.list_reports(env.db, env.uid, sid) == []


def test_stale_check_ignores_cancelled(blobs, *, db_factory):
    repo = _unit_repo(blobs, state="transcribing", db_factory=db_factory)
    cancel(repo, UID, SID)
    s = sessions_docs.get_session(repo, UID, SID)
    old = s.model_copy(update={"stage_started_at": datetime(2020, 1, 1, tzinfo=UTC)})
    out = settle_if_stale(repo, old, datetime.now(UTC) + timedelta(days=2), Settings())
    assert out.state == "cancelled" and out.error is None


# ---- validate ----


async def _staged(settings, repo, blobs, tools):
    """A session with its upload complete and `validate` queued, not yet delivered."""
    import httpx

    app = create_app(settings, db=repo, blobs=blobs, audio_tools=tools)
    data = tiny_wav()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    ) as c:
        sid = (await c.post("/v1/sessions", json={}, headers=alice_headers())).json()["session"]["id"]
        up = (
            await c.post(
                f"/v1/sessions/{sid}/audio",
                json={"content_type": "audio/wav", "size_bytes": len(data)},
                headers=alice_headers(),
            )
        ).json()
        blobs.put_bytes(f"uploads/alice/{sid}/{up['upload_id']}", data)
        await submit_goal(c, sid, alice_headers())
        assert (await c.post(f"/v1/sessions/{sid}/audio/complete", headers=alice_headers())).status_code == 202
    app.state.runner.handlers.pop("transcribe")
    return app, sid


async def test_late_validate_noops_and_keeps_the_upload(settings, blobs, *, db_factory):
    repo = db_factory(blobs)
    app, sid = await _staged(settings, repo, blobs, StubTools(probe=OK))
    cancel(repo, "alice", sid)
    app.state.queue.drain()
    s = sessions_docs.get_session(repo, "alice", sid)
    assert s.state == "cancelled" and s.error is None
    assert s.steps["validate"].status != "failed"
    assert len(blobs.list_keys(f"uploads/alice/{sid}/")) == 1  # data kept
    assert sessions_docs.list_recordings(repo, "alice", sid) == []


async def test_cancel_mid_validate_stops_and_keeps_blobs(settings, blobs, *, db_factory):
    repo = db_factory(blobs)
    holder = {}
    tools = DeletingTools(lambda: cancel(repo, "alice", holder["sid"]), probe=OK)
    app, sid = await _staged(settings, repo, blobs, tools)
    holder["sid"] = sid
    app.state.queue.drain()
    s = sessions_docs.get_session(repo, "alice", sid)
    assert s.state == "cancelled" and s.error is None
    assert s.steps["validate"].status != "failed"
    assert sessions_docs.get_status(repo, "alice", sid).state == "cancelled"
    assert blobs.list_keys(f"uploads/alice/{sid}/")  # staged upload not purged
    assert f"{sid}-transcribe" not in app.state.queue.seen  # nothing handed on


async def test_cancel_mid_validate_then_failing_file_check_keeps_everything(settings, blobs, *, db_factory):
    """Cancel lands while ffprobe runs, then the probe fails: no purge, no stub over cancelled."""
    repo = db_factory(blobs)
    holder = {}

    class CancellingBadProbe(StubTools):
        def probe(self, path, fmt=None):
            cancel(repo, "alice", holder["sid"])
            return super().probe(path, fmt)

    tools = CancellingBadProbe(probe_error=True)
    app, sid = await _staged(settings, repo, blobs, tools)
    holder["sid"] = sid
    app.state.queue.drain()
    s = sessions_docs.get_session(repo, "alice", sid)  # the session doc survives
    assert s.state == "cancelled" and s.error is None
    assert sessions_docs.get_status(repo, "alice", sid).state == "cancelled"  # no upload_failed stub
    assert blobs.list_keys(f"uploads/alice/{sid}/")  # audio kept


async def test_cancel_racing_the_discard_keeps_the_audio(settings, blobs, monkeypatch, *, db_factory):
    """Cancel commits after fail() decides to discard but before the discard transaction:
    the discard refuses, and the audio must not have been purged (discard runs before purge)."""
    repo = db_factory(blobs)
    holder = {}
    real = sessions_deletion.discard_failed_upload

    def cancel_then_discard(db, uid, sid, code):
        cancel(repo, uid, sid)  # lands just before the transactional discard
        return real(db, uid, sid, code)

    monkeypatch.setattr(sessions_deletion, "discard_failed_upload", cancel_then_discard)
    tools = StubTools(probe_error=True)
    app, sid = await _staged(settings, repo, blobs, tools)
    holder["sid"] = sid
    app.state.queue.drain()
    s = sessions_docs.get_session(repo, "alice", sid)
    assert s.state == "cancelled" and s.error is None
    assert sessions_docs.get_status(repo, "alice", sid).state == "cancelled"
    assert blobs.list_keys(f"uploads/alice/{sid}/")  # audio not purged


async def test_cancel_after_blob_writes_in_validate_keeps_them(settings, blobs, monkeypatch, *, db_factory):
    """Cancel lands right after the original is moved: ensure_active stops, nothing purged."""
    repo = db_factory(blobs)
    app, sid = await _staged(settings, repo, blobs, StubTools(probe=OK))
    real = blobs.delete_prefix

    def cancelling(prefix):
        real(prefix)
        if prefix.startswith("uploads/"):
            cancel(repo, "alice", sid)

    monkeypatch.setattr(blobs, "delete_prefix", cancelling)
    app.state.queue.drain()
    s = sessions_docs.get_session(repo, "alice", sid)
    assert s.state == "cancelled" and s.error is None
    assert blobs.exists(f"alice/{sid}/audio/original.wav")
    assert blobs.exists(f"alice/{sid}/audio/canonical.flac")
    assert f"{sid}-transcribe" not in app.state.queue.seen


# ---- transcribe / poll ----


def test_late_transcribe_noops_with_cancelled(make_env):  # noqa: F811
    tenv = make_env()
    cancel(tenv.db, UID, SID)
    r = tenv.start()
    assert (r.status_code, r.outcome) == (200, "cancelled")
    assert tenv.stt.submits == 0 and tenv.queue.pending == []
    assert tenv.session.state == "cancelled" and tenv.session.error is None


def test_cancel_during_stt_start_enqueues_no_poll(make_env):  # noqa: F811
    tenv = make_env()
    orig = tenv.stt.start

    async def start(audio, params):
        handle = await orig(audio, params)
        cancel(tenv.db, UID, SID)
        return handle

    tenv.stt.start = start
    r = tenv.start()
    assert (r.status_code, r.outcome) == (200, "cancelled")
    assert tenv.queue.pending == []
    assert tenv.session.state == "cancelled" and tenv.session.error is None


def test_late_poll_noops_with_cancelled(make_env):  # noqa: F811
    tenv = make_env()
    tenv.start()
    cancel(tenv.db, UID, SID)
    r = tenv.poll(1)
    assert (r.status_code, r.outcome) == (200, "cancelled")
    assert tenv.queue.pending == [] or all(p.n == 1 for p in tenv.queue.pending)
    assert tenv.session.state == "cancelled" and tenv.detection_tasks == []


def test_cancel_mid_poll_discards_the_result_and_keeps_state(make_env):  # noqa: F811
    tenv = make_env()
    tenv.start()
    tenv.queue.pending.clear()
    orig = tenv.stt.poll

    async def poll(handle):
        out = await orig(handle)
        cancel(tenv.db, UID, SID)  # lands while the provider answers
        return out

    tenv.stt.poll = poll
    tenv.clock.advance(60)
    r = tenv.poll(1)
    assert (r.status_code, r.outcome) == (200, "cancelled")
    s = tenv.session
    assert s.state == "cancelled" and s.error is None
    assert s.steps["transcribe"].status != "failed" and s.steps["transcribe"].stt_operation
    with pytest.raises(NotFoundError):
        sessions_docs.get_transcript(tenv.db, UID, SID, "current")
    assert tenv.detection_tasks == []


def test_cancel_before_transcript_commit_keeps_cancelled_state(make_env, monkeypatch):  # noqa: F811
    """Cancel lands after the last active check but before the transcript transaction."""
    from onolys_api.transcription import transcribe

    commit = transcribe.transition_session

    def cancel_then_commit(repo, uid, sid, *args, **kwargs):
        cancel(repo, uid, sid)
        return commit(repo, uid, sid, *args, **kwargs)

    monkeypatch.setattr(transcribe, "transition_session", cancel_then_commit)
    tenv = make_env()
    tenv.start()
    tenv.queue.pending.clear()
    tenv.clock.advance(60)
    r = tenv.poll(1)
    assert (r.status_code, r.outcome) == (200, "cancelled")
    assert tenv.session.state == "cancelled" and tenv.session.error is None
    assert not tenv.detection_tasks
    with pytest.raises(NotFoundError):
        sessions_docs.get_transcript(tenv.db, UID, SID, "current")


# ---- run ----


async def test_late_run_noops_with_cancelled(env):  # noqa: F811
    sid = await env.start()
    assert cancel(env.db, env.uid, sid) == ("cancelled", True)
    env.drain()
    s = sessions_docs.get_session(env.db, env.uid, sid)
    assert s.state == "cancelled" and s.error is None
    assert report_docs.list_reports(env.db, env.uid, sid) == []


async def test_cancel_mid_run_aborts_at_the_next_stage_and_never_reports(env):  # noqa: F811
    from onolys_api.factory import Adapters

    class CancelAtCode(RecordingEvaluation):
        async def run(self, ctx, transcript, speaker_map, params, progress_cb=None):
            def cb(stage, status):
                if progress_cb:
                    progress_cb(stage, status)
                if stage == "code" and status == "started":
                    cancel(env.db, env.uid, holder["sid"])  # lands mid-run

            return await super().run(ctx, transcript, speaker_map, params, cb)

    holder = {}
    env.app.state.adapters = Adapters(stt=env.stt, evaluation=CancelAtCode())
    sid = holder["sid"] = await env.start()
    env.drain()
    s = sessions_docs.get_session(env.db, env.uid, sid)
    assert s.state == "cancelled" and s.error is None
    assert report_docs.list_reports(env.db, env.uid, sid) == []
    assert sessions_docs.get_status(env.db, env.uid, sid).state == "cancelled"
    (run,) = run_docs.list_runs(env.db, env.uid, sid)
    assert run.error == "cancelled"
    assert env.blobs.exists(f"{env.uid}/{sid}/audio/canonical.flac")  # data kept


async def test_cancelled_session_keeps_transcripts_and_blobs(env):  # noqa: F811
    sid = await env.submit()
    drain_until_task(env.q, "detect-clinician")
    cancel(env.db, env.uid, sid)
    env.drain()
    assert sessions_docs.get_transcript(env.db, env.uid, sid, "current")
    assert env.blobs.list_keys(f"{env.uid}/{sid}/audio/")
    assert sessions_docs.get_session(env.db, env.uid, sid).state == "cancelled"
