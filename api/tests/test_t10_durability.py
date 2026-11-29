"""Async/durability fixes (loop-safe transcript upload,
validate publishes the validated bytes + complete/request_upload race, rejection logs,
voice relay first frame + lease-guarded checkpoint). Uses the Firestore emulator and bounded events."""

import asyncio
import hashlib
import json
import logging
import threading
from types import SimpleNamespace

import httpx
import pytest
from helpers.audio import StubTools, alice_headers, tiny_wav
from helpers.auth import emulator_token
from helpers.voice import serve
from log_helpers import render
from voice.test_relay import Env as VoiceEnv
from voice.test_relay import connect, expect_close

from onolys_api.app import create_app
from onolys_api.audio.ffmpeg import ProbeResult
from onolys_api.data import docs as data_docs
from onolys_api.sessions import lifecycle as sessions_lifecycle
from onolys_api.sessions.state import advance
from onolys_api.tasks.errors import PermanentError, UploadFailedError
from onolys_api.tasks.handlers import HandlerSpec
from onolys_api.tasks.queue import TaskPayload
from onolys_api.tasks.runner import TaskRunner
from onolys_api.voice import interviews as voice_interviews

pytestmark = pytest.mark.unit


# ---- the transcript upload keeps the event loop free ----


class RecordingQueue:
    def __init__(self):
        self.payloads: list[TaskPayload] = []

    def enqueue(self, payload, delay_s=0.0):
        self.payloads.append(payload)


async def test_transcript_upload_does_not_block_the_event_loop(settings, blobs, monkeypatch, *, db_factory):
    repo = db_factory(blobs)
    gate = SimpleNamespace(
        armed=False, entered=threading.Event(), release=threading.Event(), timed_out=False
    )
    get_session = data_docs.get_session

    def gated_get_session(db, uid, sid):
        if db is repo and gate.armed:
            gate.armed = False
            gate.entered.set()
            if not gate.release.wait(1.0):
                gate.timed_out = True
        return get_session(db, uid, sid)

    monkeypatch.setattr(data_docs, "get_session", gated_get_session)
    app = create_app(settings, db=repo, blobs=blobs)
    words = " ".join(["word"] * 30)
    body = json.dumps(
        {
            "turns": [
                {"id": "t1", "speaker": "T", "text": words, "role": "clinician"},
                {"id": "t2", "speaker": "C", "text": words, "role": "client"},
            ]
        }
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    ) as c:
        sid = (await c.post("/v1/sessions", json={}, headers=alice_headers())).json()["session"]["id"]
        gate.armed = True
        put = asyncio.create_task(
            c.put(
                f"/v1/sessions/{sid}/transcript",
                content=body,
                headers={**alice_headers(), "Content-Type": "application/json"},
            )
        )
        await asyncio.to_thread(gate.entered.wait, 2.0)
        try:
            health = await asyncio.wait_for(c.get("/v1/healthz"), 3.0)
        finally:
            gate.release.set()
        r = await put
    assert health.status_code == 200
    assert not gate.timed_out, "the handler blocked the event loop on the sync repo call"
    assert r.status_code == 202, r.text


# ---- the published original is the validated bytes; complete vs request_upload ----


async def _staged_session(settings, repo, blobs, data):
    app = create_app(
        settings,
        db=repo,
        blobs=blobs,
        audio_tools=StubTools(
            probe=ProbeResult(duration_s=900.0, audio_streams=1, video_streams=0)
        ),
    )
    c = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    )
    sid = (await c.post("/v1/sessions", json={}, headers=alice_headers())).json()["session"]["id"]
    up = (
        await c.post(
            f"/v1/sessions/{sid}/audio",
            json={"content_type": "audio/wav", "size_bytes": len(data)},
            headers=alice_headers(),
        )
    ).json()
    blobs.put_bytes(f"uploads/alice/{sid}/{up['upload_id']}", data)
    return app, c, sid, up["upload_id"]


async def test_original_is_the_validated_bytes_even_if_staging_is_overwritten(settings, blobs, *, db_factory):
    repo = db_factory(blobs)
    good, other = tiny_wav(), tiny_wav(2.0)
    app, c, sid, upload_id = await _staged_session(settings, repo, blobs, good)
    key = f"uploads/alice/{sid}/{upload_id}"
    real = blobs.download_to

    def download_then_overwrite(k, dst):
        real(k, dst)
        if k == key:  # an overlapping signed PUT lands after the bytes were validated
            blobs.put_bytes(key, other)

    blobs.download_to = download_then_overwrite
    assert (await c.post(f"/v1/sessions/{sid}/audio/complete", headers=alice_headers())).status_code == 202
    await c.aclose()
    app.state.runner.handlers.pop("transcribe")
    app.state.queue.drain()
    (rec,) = data_docs.list_recordings(repo, "alice", sid)
    stored = blobs.get_bytes(f"alice/{sid}/audio/original.wav")
    assert stored == good and hashlib.sha256(stored).hexdigest() == rec.sha256
    assert rec.size == len(good)


async def test_complete_refuses_when_a_new_upload_replaced_the_checked_one(settings, blobs, *, db_factory):
    repo = db_factory(blobs)
    app, c, sid, upload_id = await _staged_session(settings, repo, blobs, tiny_wav())
    app.state.queue = q = RecordingQueue()
    real_exists = blobs.exists

    def exists_then_new_upload(k):
        ok = real_exists(k)
        if k.endswith(upload_id):  # request_upload committed right after complete's check
            data_docs.update_session(repo,
                "alice",
                sid,
                {
                    "upload": {
                        "upload_id": "b" * 32,
                        "format": "wav",
                        "content_type": "audio/wav",
                        "size_bytes": 1000,
                    }
                },
            )
            blobs.delete(k)
        return ok

    blobs.exists = exists_then_new_upload
    r = await c.post(f"/v1/sessions/{sid}/audio/complete", headers=alice_headers())
    await c.aclose()
    assert r.status_code == 409 and r.json()["details"][0]["code"] == "invalid_state"
    assert data_docs.get_session(repo, "alice", sid).state == "uploading"  # not stuck in validating
    assert q.payloads == []  # no validate task for an upload that is gone


async def test_request_upload_sets_state_and_upload_in_one_write(settings, blobs, monkeypatch, *, db_factory):
    repo = db_factory(blobs)
    real = sessions_lifecycle.transition_session
    written = []

    def spy(db, uid, sid, plan, children=()):
        def inspect(session, status):
            result = plan(session, status)
            written.append(result[0] if result else {})
            return result

        return real(db, uid, sid, inspect, children)

    monkeypatch.setattr(sessions_lifecycle, "transition_session", spy)
    _, c, sid, upload_id = await _staged_session(settings, repo, blobs, tiny_wav())
    await c.aclose()
    assert any(f.get("state") == "uploading" and "upload" in f for f in written), written
    s = data_docs.get_session(repo, "alice", sid)
    assert s.state == "uploading" and s.upload.upload_id == upload_id


# ---- a user-file rejection is not a `status=failed` alert line ----


def _lines(caplog):
    return [json.loads(render(r)) for r in caplog.records if r.name.startswith("onolys_api")]


def test_user_file_rejection_logs_a_warning_not_status_failed(blobs, caplog, *, db_factory):
    repo = db_factory(blobs)

    def reject(ctx):
        raise UploadFailedError("unsupported_audio")

    runner = TaskRunner(
        repo,
        RecordingQueue(),
        handlers={"validate": HandlerSpec(reject, step="validate")},
        advance=advance,
    )
    sid = _make_session(repo)
    with caplog.at_level(logging.INFO):
        r = runner.handle(TaskPayload(kind="validate", uid="alice", sid=sid))
    assert r.status_code == 200
    lines = _lines(caplog)
    assert [d for d in lines if d.get("status") == "failed"] == []
    (rej,) = [d for d in lines if d.get("status") == "rejected"]
    assert rej["error_code"] == "unsupported_audio"


def test_a_real_failure_still_logs_status_failed(blobs, caplog, *, db_factory):
    repo = db_factory(blobs)

    def boom(ctx):
        raise PermanentError("internal_error")

    runner = TaskRunner(
        repo,
        RecordingQueue(),
        handlers={"validate": HandlerSpec(boom, step="validate")},
        advance=advance,
    )
    sid = _make_session(repo)
    with caplog.at_level(logging.INFO):
        runner.handle(TaskPayload(kind="validate", uid="alice", sid=sid))
    assert len([d for d in _lines(caplog) if d.get("status") == "failed"]) == 1


def _make_session(repo):
    from onolys_api.data.models import SessionDoc, SessionStatusDoc

    sid = "a" * 32
    data_docs.create_session(repo,
        "alice",
        sid,
        SessionDoc(uid="alice", state="validating"),
        SessionStatusDoc(uid="alice", state="validating"),
    )
    return sid


# ---- voice relay ----


async def test_oversized_first_frame_is_refused_before_auth(tmp_path, db_factory):
    env = VoiceEnv(tmp_path, db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base, auth=False)
        # valid auth JSON, but padded far past any real token: refused unread, not authenticated
        await c.send({"type": "auth", "id_token": emulator_token('alice'), "pad": "x" * 70_000})
        await expect_close(c, 4401)
    assert env.voice.opened == []
    assert env.doc().state == "created"


async def test_binary_first_frame_is_unauthenticated(tmp_path, db_factory):
    env = VoiceEnv(tmp_path, db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base, auth=False)
        await c.ws.send(b"\x00" * 10)
        await expect_close(c, 4401)


async def test_a_stale_connections_handle_checkpoint_cannot_overwrite_the_new_owner(tmp_path, db_factory):
    env = VoiceEnv(tmp_path, db_factory=db_factory)
    env.interview(
        state="live", conn_id="new-owner", resumption_handle="new-handle", duration_s=42.0
    )
    assert (
        voice_interviews.update_interview_if_conn(env.db,
            "alice", "i1", "stale-instance", {"resumption_handle": "old", "duration_s": 1.0}
        )
        is False
    )
    d = env.doc()
    assert d.resumption_handle == "new-handle" and d.duration_s == 42.0
