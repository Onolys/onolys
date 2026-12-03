"""Voice relay, fixture adapter + manual clock: protocol, reconnect, ownership and edge paths."""

import asyncio
import json
import logging
import threading
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
import websockets
from fastapi.testclient import TestClient
from helpers.auth import emulator_token
from helpers.logging import render
from helpers.privacy import find_leaks
from helpers.settings import settings_from_env
from helpers.voice import ManualClock, serve
from starlette.websockets import WebSocketDisconnect, WebSocketState

import onolys_api.voice.relay as relay
from onolys_api.app import create_app
from onolys_api.external.firestore.store import NotFoundError
from onolys_api.external.gcs.local import LocalBlobStore
from onolys_api.external.voice.provider import (
    AudioOut,
    Closed,
    ConnectedTimer,
    FixtureVoice,
    GoAway,
    Interrupted,
    ResumptionHandle,
    TurnComplete,
    tone_pcm24k,
)
from onolys_api.usage import docs as usage_docs
from onolys_api.utils.config import Settings
from onolys_api.voice import docs as interview_docs
from onolys_api.voice import service as voice_service
from onolys_api.voice.docs import InterviewDoc
from onolys_api.voice.relay import Relay
from onolys_api.voice.service import load_scenarios, settle_interview

pytestmark = pytest.mark.unit
ORIGIN = "https://app.onolys.com"
SCENARIO = "sample-drinking-ambivalent"
SC = load_scenarios()[SCENARIO]
TONE = tone_pcm24k(20)
T0 = datetime(2026, 11, 21, 12, 0, tzinfo=UTC)


class SeqVoice:
    """Open i -> `voices[i]` (the last repeats): different upstream behaviour per reopen."""

    def __init__(self, *voices: FixtureVoice) -> None:
        self.voices = list(voices)
        self.opened = []

    async def open(self, params):
        self.opened.append(params)
        v = self.voices[min(len(self.opened) - 1, len(self.voices) - 1)]
        return await v.open(params)


def _settings(**kw) -> Settings:
    return Settings(env="test", service_mode="voice", cors_origins=(ORIGIN,), **kw)


class Env:
    def __init__(self, tmp_path, voice=None, *, db_factory, **settings):
        self.db = db_factory(LocalBlobStore(tmp_path / "b"))
        self.clock = ManualClock(T0)
        self.voice = voice or FixtureVoice([AudioOut(TONE), TurnComplete()])
        self.app = create_app(_settings(**settings), db=self.db)
        self.app.state.voice_adapter = self.voice
        self.app.state.voice_clock = self.clock

    def interview(self, uid="alice", iid="i1", state="created", **kw):
        interview_docs.create_interview(self.db,
            uid, iid,
            InterviewDoc(
                uid=uid, scenario_id=SCENARIO, voice="Kore", state=state, created_at=T0,
                reservation_date="2026-11-21", **kw,
            ),
        )  # fmt: skip

    def doc(self, uid="alice", iid="i1"):
        return interview_docs.get_interview(self.db, uid, iid)


class Client:
    """A connected ws that records every server frame and leak-scans it."""

    def __init__(self, ws):
        self.ws = ws
        self.frames: list[str | bytes] = []

    async def recv(self, timeout=2.0):
        f = await asyncio.wait_for(self.ws.recv(), timeout)
        self.frames.append(f)
        if isinstance(f, str):
            assert find_leaks(f, SC) == []
        return f

    async def recv_json(self, timeout=2.0) -> dict:
        while True:
            f = await self.recv(timeout)
            if isinstance(f, str):
                return json.loads(f)

    async def drain_json(self, wait=0.05) -> list[dict]:
        out = []
        try:
            while True:
                f = await self.recv(wait)
                if isinstance(f, str):
                    out.append(json.loads(f))
        except (TimeoutError, websockets.ConnectionClosed):
            return out

    async def send(self, obj):
        await self.ws.send(json.dumps(obj))


async def connect(base, iid="i1", token=None) -> Client:
    if token is None:
        token = emulator_token("alice")
    ws = await websockets.connect(
        f"{base}/v1/voice/{iid}",
        origin=ORIGIN,
        subprotocols=["onolys-voice", f"firebase.{token}"],
    )
    assert ws.subprotocol == "onolys-voice"
    return Client(ws)


async def expect_close(c: Client, code: int):
    with pytest.raises(websockets.ConnectionClosed) as ei:
        while True:
            await c.recv()
    assert ei.value.rcvd.code == code


async def ready(c: Client) -> dict:
    msg = await c.recv_json()
    assert msg["type"] == "ready"
    return msg


# ---- auth and ownership ----


@pytest.mark.parametrize(
    "protocols",
    [
        [],
        ["onolys-voice"],
        ["firebase.invalid"],
        ["onolys-voice", "firebase."],
        ["onolys-voice", "firebase.invalid"],
        ["onolys-voice", "firebase.invalid", "firebase.other"],
    ],
)
async def test_bad_or_missing_auth_denies_the_handshake(tmp_path, protocols, *, db_factory):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        with pytest.raises(websockets.InvalidStatus) as rejected:
            await websockets.connect(f"{base}/v1/voice/i1", origin=ORIGIN, subprotocols=protocols)
        assert rejected.value.response.status_code == 403
    assert env.voice.opened == []
    assert env.app.state.voice_connections == {}
    assert env.doc().state == "created"


@pytest.mark.parametrize("origin", ["https://unlisted.example", None])
async def test_origin_must_be_allowed(tmp_path, origin, *, db_factory):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview()
    token = emulator_token("alice")
    async with serve(env.app) as base:
        with pytest.raises(websockets.InvalidStatus) as rejected:
            await websockets.connect(
                f"{base}/v1/voice/i1",
                origin=origin,
                subprotocols=["onolys-voice", f"firebase.{token}"],
            )
        assert rejected.value.response.status_code == 403
    assert env.voice.opened == []


async def test_wrong_owner_and_unknown_interview_rejected_alike(tmp_path, *, db_factory):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview("alice")
    async with serve(env.app) as base:
        for iid, tok in (("i1", emulator_token("bob")), ("nope", emulator_token("alice"))):
            c = await connect(base, iid=iid, token=tok)
            assert await c.recv_json() == {"type": "error", "code": "interview_not_found"}
            await expect_close(c, 4404)
    assert env.voice.opened == []
    assert env.doc().state == "created"


@pytest.mark.parametrize("state", ["ended", "abandoned", "uploaded"])
async def test_not_live_states_rejected(tmp_path, state, *, db_factory):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview(state=state)
    async with serve(env.app) as base:
        c = await connect(base)
        assert await c.recv_json() == {"type": "error", "code": "interview_not_live"}
        await expect_close(c, 4409)
    assert env.voice.opened == []


# ---- audio ----


async def test_ready_audio_down_audio_up_and_prompt_stays_server_side(
    tmp_path, caplog, *, db_factory
):
    caplog.set_level(logging.DEBUG)
    env = Env(tmp_path, db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base)
        r = await ready(c)
        assert r == {
            "type": "ready",
            "resumed": False,
            "elapsed_s": 0.0,
            "max_s": 600,
            "warn_s": 480,
        }
        assert env.doc().state == "live"
        got = [await c.recv() for _ in range(2)]  # ai_speaking on, then the tone
        assert json.loads(got[0]) == {"type": "ai_speaking", "on": True}
        assert got[1] == TONE
        assert (await c.recv_json()) == {"type": "ai_speaking", "on": False}
        await c.ws.send(b"\x01\x02" * 80)
        await asyncio.sleep(0.1)
        assert env.voice.opened[0].system_prompt.startswith("You are role-playing")
        assert env.voice.opened[0].voice == "Kore"
        await c.ws.close()
    assert find_leaks(" ".join(str(f) for f in c.frames if isinstance(f, str)), SC) == []
    assert find_leaks(caplog.text, SC) == []
    assert SC["hidden_info"] not in caplog.text
    assert env.voice.opened[0].system_prompt not in caplog.text


# ---- clock ----


async def test_warn_at_480_and_time_up_at_600_ends_the_interview(tmp_path, *, db_factory):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base)
        await ready(c)
        await c.drain_json()
        await env.clock.advance(479)
        assert await c.drain_json() == []
        await env.clock.advance(2)
        assert await c.recv_json() == {"type": "warn", "at_s": 480}
        await env.clock.advance(118)
        assert await c.drain_json() == []
        await env.clock.advance(2)
        assert await c.recv_json() == {"type": "time_up"}
        await expect_close(c, 1000)
    d = env.doc()
    assert d.state == "ended" and d.duration_s == 600.0 and d.ended_at is not None
    assert env.voice.sessions[0].close_calls >= 1  # upstream closed with the interview


async def test_client_end_records_duration_and_settles(tmp_path, *, db_factory):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base)
        await ready(c)
        await env.clock.advance(150)
        await c.send({"type": "end"})
        await expect_close(c, 1000)
    d = env.doc()
    assert d.state == "ended" and d.duration_s == 150.0


# ---- reconnect ----


async def _drop_and_return(env, base, gap_s, first_s=100, *, handle=None):
    c = await connect(base)
    await ready(c)
    for _ in range(250):  # let the upstream's handle checkpoint land before the clock moves
        if handle is None or env.doc().resumption_handle == handle:
            break
        await asyncio.sleep(0.02)
    await env.clock.advance(first_s)
    await c.ws.close()
    for _ in range(100):
        d = env.doc()
        if d.disconnected_at is not None:
            break
        await asyncio.sleep(0.02)
    assert d.state == "live" and d.disconnected_at is not None
    assert d.duration_s == first_s
    await env.clock.advance(gap_s)
    return await connect(base)


async def test_reconnect_within_window_resumes_with_elapsed_and_handle(tmp_path, *, db_factory):
    voice = SeqVoice(
        FixtureVoice([AudioOut(TONE), ResumptionHandle("h-1")]),
        FixtureVoice([TurnComplete()]),
    )
    env = Env(tmp_path, voice=voice, db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c2 = await _drop_and_return(env, base, gap_s=59, handle="h-1")
        r = await ready(c2)
        assert r["resumed"] is True and r["elapsed_s"] == 100.0
        assert voice.opened[1].resumption_handle == "h-1"
        await env.clock.advance(381)  # 100 + 381 > 480: warn once, from the carried elapsed
        assert await c2.recv_json() == {"type": "warn", "at_s": 480}
        await env.clock.advance(119)  # 100 + 500 = 600
        assert (await c2.recv_json())["type"] == "time_up"
    assert env.doc().duration_s == 600.0 and env.doc().state == "ended"


async def test_reconnect_after_window_does_not_resume(tmp_path, *, db_factory):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c2 = await _drop_and_return(env, base, gap_s=61)
        assert await c2.recv_json() == {"type": "error", "code": "interview_not_live"}
        await expect_close(c2, 4409)
    d = env.doc()
    assert d.state == "ended" and d.duration_s == 100.0
    assert len(env.voice.opened) == 1  # no second upstream


async def test_new_connection_takes_over_a_stale_one(tmp_path, *, db_factory):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c1 = await connect(base)
        await ready(c1)
        await env.clock.advance(30)
        c2 = await connect(base)
        r = await ready(c2)
        assert r["resumed"] is True and r["elapsed_s"] == 30.0
        await expect_close(c1, 1000)


# ---- upstream trouble is invisible ----


async def test_upstream_drop_reopens_with_handle_and_client_sees_nothing(tmp_path, *, db_factory):
    voice = SeqVoice(
        FixtureVoice(
            [ResumptionHandle("h-9"), TurnComplete()], fail_events_after=1
        ),  # one event, then drops
        FixtureVoice([AudioOut(TONE)]),
    )
    env = Env(tmp_path, voice=voice, db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base)
        await ready(c)
        msgs = await c.drain_json(0.15)
        assert [m["type"] for m in msgs] == ["ai_speaking"]  # only the tone from the new session
        assert len(voice.opened) == 2
        assert voice.opened[1].resumption_handle == "h-9"
        assert TONE in c.frames
        assert env.doc().state == "live"


async def test_goaway_reopens_with_latest_handle(tmp_path, *, db_factory):
    voice = SeqVoice(
        FixtureVoice([ResumptionHandle("h-a"), GoAway(5.0), AudioOut(b"never")]),
        FixtureVoice([AudioOut(TONE)]),
    )
    env = Env(tmp_path, voice=voice, db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base)
        await ready(c)
        msgs = await c.drain_json(0.15)
        assert all(m["type"] == "ai_speaking" for m in msgs)
        assert len(voice.opened) == 2 and voice.opened[1].resumption_handle == "h-a"
        assert b"never" not in c.frames


async def test_upstream_unavailable_at_open_then_reconnect_possible(tmp_path, *, db_factory):
    env = Env(tmp_path, voice=FixtureVoice(fail_open=True), db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base)
        assert await c.recv_json() == {"type": "error", "code": "upstream_unavailable"}
        await expect_close(c, 1011)
    d = env.doc()
    assert d.state == "live" and d.disconnected_at is not None


async def test_persistent_upstream_failure_surfaces_error(tmp_path, monkeypatch, *, db_factory):
    import onolys_api.voice.relay as relay

    monkeypatch.setattr(relay, "RELAY_REOPEN_BACKOFF_S", 0.05)
    env = Env(
        tmp_path, voice=FixtureVoice([TurnComplete()], fail_events_after=0), db_factory=db_factory
    )
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base)
        await ready(c)
        msgs = await c.drain_json(0.3)
        assert {"type": "error", "code": "upstream_unavailable"} in msgs


async def test_upstream_that_closes_right_after_every_open_gives_up_with_error(
    tmp_path, monkeypatch, *, db_factory
):
    # mirrors the real Gemini adapter: any failure becomes `Closed(reason)` (never an exception)
    import onolys_api.voice.relay as relay

    monkeypatch.setattr(relay, "RELAY_REOPEN_BACKOFF_S", 0.0)
    voice = FixtureVoice([Closed("boom")])
    env = Env(tmp_path, voice=voice, db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base)
        await ready(c)
        msgs = await c.drain_json(0.3)
        assert {"type": "error", "code": "upstream_unavailable"} in msgs
    assert len(voice.opened) == relay.RELAY_MAX_REOPENS + 1
    d = env.doc()
    assert d.state == "live" and d.disconnected_at is not None  # re-attach stays possible


async def test_reopen_backs_off_between_fruitless_reopens(tmp_path, monkeypatch, *, db_factory):
    import onolys_api.voice.relay as relay

    monkeypatch.setattr(relay, "RELAY_REOPEN_BACKOFF_S", 0.15)
    voice = FixtureVoice([Closed("boom")])
    env = Env(tmp_path, voice=voice, db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base)
        await ready(c)
        await asyncio.sleep(0.1)
        assert len(voice.opened) <= 2  # not a hot loop: the later reopens wait
        msgs = await c.drain_json(1.5)
        assert {"type": "error", "code": "upstream_unavailable"} in msgs


class _StreamVoice:
    """Upstream that streams AI audio continuously (a send races the client drop)."""

    def __init__(self):
        self.closed = 0

    async def open(self, params):
        outer = self

        class S:
            async def send_audio(self, pcm):
                pass

            async def events(self):
                while True:
                    yield AudioOut(TONE)
                    await asyncio.sleep(0.001)

            async def close(self):
                outer.closed += 1

        return S()


async def test_client_drop_seen_by_a_send_is_a_clean_disconnect(tmp_path, caplog, *, db_factory):
    caplog.set_level(logging.INFO)
    env = Env(tmp_path, voice=_StreamVoice(), db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base)
        await ready(c)
        await env.clock.advance(35)
        c.ws.transport.abort()  # abrupt drop while AI audio is streaming
        await asyncio.sleep(0.15)
    d = env.doc()
    assert d.state == "live" and d.disconnected_at is not None
    assert d.duration_s == 35.0
    assert "voice_error" not in caplog.text and "internal_error" not in caplog.text
    assert env.voice.closed >= 1


@pytest.mark.parametrize(
    "exc",
    [
        RuntimeError("Unexpected ASGI message 'websocket.send', after sending 'websocket.close'"),
        WebSocketDisconnect(1006),
    ],
)
@pytest.mark.parametrize("kind", ["json", "audio"])
async def test_send_on_a_dropped_client_is_a_client_drop_not_an_internal_error(exc, kind):
    import onolys_api.voice.relay as relay

    class Dead:
        application_state = WebSocketState.CONNECTED

        async def send_text(self, _):
            raise exc

        async def send_bytes(self, _):
            raise exc

    r = relay.Relay.__new__(relay.Relay)
    r.ws, r._send_lock = Dead(), asyncio.Lock()
    with pytest.raises(relay._Fatal) as ei:
        await (r.send_json({"type": "x"}) if kind == "json" else r.send_audio(b"\x00\x00"))
    assert ei.value.outcome == "client_drop"


# ---- live-state poll (SEC1), ownership, lease ----


async def advance_checkpoints(env, seconds):
    """Wait for each real database checkpoint before advancing the manual clock again."""
    sleep = env.clock.sleep
    scheduled = asyncio.Event()

    async def next_sleep(delay):
        if delay == 10:
            scheduled.set()
        await sleep(delay)

    env.clock.sleep = next_sleep
    try:
        for _ in range(int(seconds // 10)):
            scheduled.clear()
            await env.clock.advance(10)
            # Scheduling the next poll means the preceding read and write have completed.
            await asyncio.wait_for(scheduled.wait(), 5)
        await env.clock.advance(seconds % 10)
    finally:
        env.clock.sleep = sleep


async def test_poll_checkpoints_duration_and_seen_at_every_10s(tmp_path, *, db_factory):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base)
        await ready(c)
        await advance_checkpoints(env, 25)
        d = env.doc()
        assert d.duration_s == 20.0 and d.seen_at == T0 + timedelta(seconds=20)
        await c.ws.close()


async def test_rest_end_while_socket_live_closes_socket_and_charges_long_interview(
    tmp_path, *, db_factory
):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview()
    settings = env.app.state.settings
    async with serve(env.app) as base:
        c = await connect(base)
        await ready(c)
        await advance_checkpoints(env, 45)
        d = settle_interview(env.db, settings, "alice", "i1", "ended", env.clock.wall())
        assert d.refunded is False  # 40 s recorded + 5 s since the checkpoint >= 30
        await env.clock.advance(10)  # the next poll sees `ended`
        msgs = await c.drain_json(0.15)
        assert {"type": "error", "code": "interview_not_live"} in msgs
        await expect_close(c, 4409)
    assert env.voice.sessions[0].close_calls >= 1
    assert env.doc().duration_s == 40.0  # the relay did not rewrite a settled interview


async def test_immediate_rest_end_gets_at_most_one_poll_interval_of_upstream(
    tmp_path, *, db_factory
):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview()
    settings = env.app.state.settings
    async with serve(env.app) as base:
        c = await connect(base)
        await ready(c)
        await env.clock.advance(3)
        d = settle_interview(env.db, settings, "alice", "i1", "ended", env.clock.wall())
        assert d.refunded is True  # honest short interview
        await env.clock.advance(10)
        await expect_close(c, 4409)


async def test_non_owner_cannot_cut_the_owners_socket(tmp_path, *, db_factory):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview("alice")
    async with serve(env.app) as base:
        c1 = await connect(base)
        await ready(c1)
        c2 = await connect(base, token=emulator_token("bob"))
        assert await c2.recv_json() == {"type": "error", "code": "interview_not_found"}
        await expect_close(c2, 4404)
        await asyncio.sleep(0.1)
        assert c1.ws.close_code is None  # alice's socket was not taken over
        await env.clock.advance(15)
        assert c1.ws.close_code is None and len(env.voice.opened) == 1


async def test_stale_connection_lease_closes_the_older_connection(tmp_path, *, db_factory):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base)
        await ready(c)
        interview_docs.update_interview(env.db, "alice", "i1", {"conn_id": "another-instance"})
        await env.clock.advance(10)
        msgs = await c.drain_json(0.15)
        assert {"type": "error", "code": "interview_not_live"} in msgs
        await expect_close(c, 4409)
    d = env.doc()
    assert d.conn_id == "another-instance" and d.disconnected_at is None  # newer owner untouched


async def test_superseded_connections_final_checkpoint_does_not_mark_the_new_owner(
    tmp_path, *, db_factory
):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base)
        await ready(c)
        await env.clock.advance(5)
        interview_docs.update_interview(env.db, "alice", "i1", {"conn_id": "another-instance"})
        await c.ws.close()  # the old connection sees a client drop and writes its final checkpoint
        await asyncio.sleep(0.1)
    d = env.doc()
    assert d.conn_id == "another-instance" and d.disconnected_at is None


async def test_poll_checkpoint_clears_a_stale_disconnected_at(tmp_path, *, db_factory):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base)
        await ready(c)
        interview_docs.update_interview(env.db, "alice", "i1", {"disconnected_at": T0})
        await advance_checkpoints(env, 10)
        assert env.doc().disconnected_at is None
        await c.ws.close()


async def test_stale_created_interview_is_refused_and_refunded(tmp_path, *, db_factory):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview()
    await env.clock.advance(600 + 60 + 1)  # older than AI_MAX_SECONDS + AI_RECONNECT_SECONDS
    async with serve(env.app) as base:
        c = await connect(base)
        assert await c.recv_json() == {"type": "error", "code": "interview_not_live"}
        await expect_close(c, 4409)
    d = env.doc()
    assert d.state == "abandoned" and d.refunded is True
    assert env.voice.opened == []


async def test_created_interview_inside_the_start_window_is_served(tmp_path, *, db_factory):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview()
    await env.clock.advance(600)
    async with serve(env.app) as base:
        c = await connect(base)
        await ready(c)
        await c.ws.close()
    assert env.doc().live_at is not None


# ---- mic gate ----


@pytest.mark.parametrize("gate", [True, False])
async def test_mic_gate_drops_frames_while_ai_speaks(tmp_path, gate, *, db_factory):
    # the tone starts "speaking" and no TurnComplete follows: the AI is speaking throughout
    voice = FixtureVoice([AudioOut(TONE)])
    env = Env(tmp_path, voice=voice, ai_mic_gate=gate, db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base)
        await ready(c)
        await c.drain_json(0.15)
        await c.ws.send(b"\x07\x07" * 10)
        await asyncio.sleep(0.1)
        sent = voice.sessions[0].sent
        assert (sent == []) if gate else (sent == [b"\x07\x07" * 10])


async def test_voice_service_mode_is_accepted_and_serves_only_health(tmp_path, *, db_factory):
    import httpx

    assert (
        settings_from_env(
            {"APP_BASE_URL": "https://app.onolys.com", "ENV": "local", "SERVICE_MODE": "voice"}
        ).service_mode
        == "voice"
    )
    env = Env(tmp_path, db_factory=db_factory)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=env.app), base_url="http://t"
    ) as c:
        body = (await c.get("/v1/healthz")).json()
        gone = [(await c.get(p)).status_code for p in ("/v1/interviews/x", "/v1/scenarios")]
    assert body["service_mode"] == "voice" and gone == [404, 404]


# ---- frame size / rate caps and a reconnect cap ----


async def test_oversized_audio_frame_closes_1009_and_is_not_forwarded(tmp_path, *, db_factory):
    env = Env(tmp_path, ai_max_frame_bytes=1000, db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base)
        await ready(c)
        await c.ws.send(b"\x01\x02" * 501)  # 1002 bytes
        out = await c.drain_json()
        assert {"type": "error", "code": "frame_too_large"} in out
        await expect_close(c, 1009)
    assert env.doc().state == "live"  # the client may re-attach; the interview is not settled


async def test_audio_faster_than_the_rate_cap_closes_1008(tmp_path, *, db_factory):
    env = Env(
        tmp_path, ai_max_frame_bytes=600, ai_max_audio_bytes_per_s=1000, db_factory=db_factory
    )
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base)
        await ready(c)
        await c.ws.send(b"\x01\x02" * 250)  # 500 B, within the 1000 B window
        await c.ws.send(b"\x01\x02" * 250)  # 1000 B
        await c.ws.send(b"\x01\x02" * 250)  # 1500 B > cap
        out = await c.drain_json()
        assert {"type": "error", "code": "rate_limited"} in out
        await expect_close(c, 1008)


async def test_oversized_text_frame_closes_1009(tmp_path, *, db_factory):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base)
        await ready(c)
        await c.ws.send(json.dumps({"type": "end", "pad": "x" * 10_000}))
        out = await c.drain_json()
        assert {"type": "error", "code": "frame_too_large"} in out
        await expect_close(c, 1009)


async def test_reconnect_cap_ends_the_interview(tmp_path, *, db_factory):
    env = Env(tmp_path, ai_max_connects=3, db_factory=db_factory)
    env.interview(state="live", connects=3, disconnected_at=T0, duration_s=100.0, conn_id="old")
    async with serve(env.app) as base:
        c = await connect(base)
        assert await c.recv_json() == {"type": "error", "code": "interview_not_live"}
        await expect_close(c, 4409)
    assert env.doc().state == "ended" and len(env.voice.opened) == 0


async def test_connect_writes_relay_version_and_revision_on_the_interview(tmp_path, *, db_factory):
    env = Env(tmp_path, git_sha="abc1234", revision="voice-00042-xyz", db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base)
        await ready(c)
        await c.send({"type": "end"})
        await expect_close(c, 1000)
    r = env.doc().relay
    assert (r.relay_version, r.relay_revision) == ("abc1234", "voice-00042-xyz")


async def test_cancelled_poll_drains_its_database_checkpoint(tmp_path, monkeypatch, db_factory):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview(state="live", conn_id="c1")
    relay = Relay(SimpleNamespace(app=env.app), "i1")
    relay.uid, relay.conn_id = "alice", "c1"
    entered = asyncio.Event()
    release = threading.Event()
    written = asyncio.Event()
    loop = asyncio.get_running_loop()
    update = voice_service.update_interview_if_conn

    def delayed(*args):
        loop.call_soon_threadsafe(entered.set)
        assert release.wait(5)
        try:
            return update(*args)
        finally:
            loop.call_soon_threadsafe(written.set)

    monkeypatch.setattr(voice_service, "update_interview_if_conn", delayed)
    poll = asyncio.create_task(relay._run_poll(ConnectedTimer(env.clock, 0)))
    await asyncio.sleep(0)
    try:
        await env.clock.advance(10)
        await asyncio.wait_for(entered.wait(), 5)
        poll.cancel()
        await asyncio.sleep(0)  # deliver cancellation while the actual DB writer is held
        assert not poll.done(), "poll exited with its checkpoint writer still running"
    finally:
        release.set()
        if not poll.cancelling():
            poll.cancel()
        await asyncio.gather(poll, return_exceptions=True)
        await asyncio.wait_for(written.wait(), 5)
    assert poll.cancelled()
    assert env.doc().duration_s == 10


@pytest.mark.parametrize("lease", ["c1", "new-owner"])
async def test_relay_finish_atomically_guards_duration_and_lease(tmp_path, db_factory, lease):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview(state="live", conn_id=lease, duration_s=10, seen_at=T0)
    relay = Relay(SimpleNamespace(app=env.app), "i1")
    relay.uid, relay.conn_id = "alice", "c1"
    await env.clock.advance(40)
    await relay._finish(40)
    doc = env.doc()
    if lease == "new-owner":
        assert (doc.state, doc.duration_s, doc.seen_at) == ("live", 10, T0)
        assert usage_docs.get_usage(env.db, "alice", "2026-11-21").interview_refunds == 0
    else:
        assert (doc.state, doc.duration_s, doc.seen_at, doc.refunded) == (
            "ended",
            40,
            env.clock.wall(),
            False,
        )
        assert not voice_service.update_interview_if_conn(
            env.db,
            "alice",
            "i1",
            "c1",
            {"duration_s": 10, "seen_at": T0},
        )
        await relay._finish(1)
        assert env.doc() == doc


# ---- edge paths ----


NOT_LIVE = {"type": "error", "code": "interview_not_live"}


# ---- connection setup ----


async def test_verifier_outage_denies_and_logs_exception_class(
    tmp_path, monkeypatch, caplog, db_factory,
):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview()

    def boom(*a, **kw):
        raise ConnectionError("jwks unreachable")

    monkeypatch.setattr(env.app.state.auth, "authenticate", boom)
    async with serve(env.app) as base:
        with pytest.raises(websockets.InvalidStatus) as rejected:
            await connect(base)
        assert rejected.value.response.status_code == 403
    assert env.voice.opened == []
    assert env.doc().state == "created"
    assert any(getattr(record, "fields", {}).get("exc_class") == "ConnectionError" for record in caplog.records)
    assert "jwks unreachable" not in caplog.text


async def test_verifier_deadline_denies_the_handshake(tmp_path, monkeypatch, db_factory):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview()
    release = threading.Event()

    def verify_after_deadline(*args):
        release.wait(2)
        return SimpleNamespace(uid="alice")

    monkeypatch.setattr(env.app.state.auth, "authenticate", verify_after_deadline)
    monkeypatch.setattr(relay, "RELAY_AUTH_TIMEOUT_S", 0.05)
    try:
        async with serve(env.app) as base:
            with pytest.raises(websockets.InvalidStatus) as rejected:
                await connect(base)
            assert rejected.value.response.status_code == 403
    finally:
        release.set()
    assert env.voice.opened == []
    assert env.app.state.voice_connections == {}
    assert env.doc().state == "created"


def test_oversized_credential_is_denied_before_verification(tmp_path, monkeypatch, db_factory):
    env = Env(tmp_path, db_factory=db_factory)

    def unexpected_verification(*args):
        pytest.fail("Oversized credential reached Firebase Auth")

    monkeypatch.setattr(env.app.state.auth, "authenticate", unexpected_verification)
    # Test the application limit independently of the HTTP server's header limit.
    token = "a" * (relay.RELAY_MAX_AUTH_TOKEN_BYTES + 1)
    with TestClient(env.app) as client, pytest.raises(WebSocketDisconnect) as rejected:
        with client.websocket_connect(
            "/v1/voice/i1",
            headers={"Origin": ORIGIN},
            subprotocols=["onolys-voice", f"firebase.{token}"],
        ):
            pytest.fail("Oversized credential upgraded the connection")
    assert rejected.value.code == 4403
    assert env.voice.opened == []


async def test_unexpected_serve_error_sends_internal_error_and_frees_the_slot(
    tmp_path, monkeypatch, caplog, db_factory
):
    caplog.set_level(logging.INFO)
    env = Env(tmp_path, db_factory=db_factory)
    env.interview()

    async def boom(self, conn):
        raise ValueError("kaboom-secret")

    monkeypatch.setattr(relay.Relay, "_serve", boom)
    async with serve(env.app) as base:
        c = await connect(base)
        assert await c.recv_json() == {"type": "error", "code": "internal_error"}
        await expect_close(c, 1011)
    assert env.app.state.voice_connections == {}
    out = "\n".join(render(r) for r in caplog.records)
    assert "kaboom-secret" not in out  # only the exception class is logged
    assert "ValueError" in out


async def test_interview_vanishing_between_ownership_check_and_serve(
    tmp_path, monkeypatch, db_factory
):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview()
    get_interview = interview_docs.get_interview
    calls = 0

    def vanish_after_ownership(db, uid, iid):
        nonlocal calls
        if db is env.db:
            calls += 1
            if calls > 1:
                raise NotFoundError()
        return get_interview(db, uid, iid)

    monkeypatch.setattr(interview_docs, "get_interview", vanish_after_ownership)
    async with serve(env.app) as base:
        c = await connect(base)
        assert await c.recv_json() == {"type": "error", "code": "interview_not_found"}
        await expect_close(c, 4404)
    assert env.voice.opened == []
    assert env.app.state.voice_connections == {}


async def test_unknown_scenario_id_is_not_live(tmp_path, db_factory):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview()
    env.app.state.scenarios.clear()  # scenario removed since the interview was created
    async with serve(env.app) as base:
        c = await connect(base)
        assert await c.recv_json() == NOT_LIVE
        await expect_close(c, 4409)
    assert env.voice.opened == []
    assert env.doc().state == "created"


async def test_interview_already_at_max_duration_is_settled_not_resumed(tmp_path, db_factory):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview(state="live", duration_s=600.0, conn_id="old", live_at=env.clock.wall())
    async with serve(env.app) as base:
        c = await connect(base)
        assert await c.recv_json() == NOT_LIVE
        await expect_close(c, 4409)
    d = env.doc()
    assert d.state == "ended" and d.duration_s == 600.0
    assert env.voice.opened == []


async def test_losing_the_created_to_live_transition_refuses_connection(
    tmp_path, monkeypatch, db_factory
):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview()
    monkeypatch.setattr(voice_service, "transition_interview", lambda *a, **k: None)
    async with serve(env.app) as base:
        c = await connect(base)
        assert await c.recv_json() == NOT_LIVE
        await expect_close(c, 4409)
    assert env.voice.opened == []


async def test_client_gone_before_ready_closes_upstream_and_marks_disconnected(
    tmp_path, monkeypatch, db_factory
):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview()
    real = relay.Relay.send_json

    async def send_json(self, obj):
        if obj.get("type") == "ready":
            raise relay._Fatal("client_drop")
        await real(self, obj)

    monkeypatch.setattr(relay.Relay, "send_json", send_json)
    async with serve(env.app) as base:
        c = await connect(base)
        await asyncio.sleep(0.1)
        await c.ws.close()
    d = env.doc()
    assert d.state == "live" and d.disconnected_at is not None  # re-attach still possible
    assert env.voice.sessions[0].close_calls >= 1
    assert env.app.state.voice_connections == {}


# ---- client frames ----


async def test_junk_text_frames_are_ignored_until_a_real_end(tmp_path, db_factory):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base)
        await ready(c)
        await c.ws.send("not json at all")
        await c.ws.send("[1, 2, 3]")  # valid JSON, not an object
        await c.ws.send('{"type": "hello"}')  # unknown type
        await asyncio.sleep(0.1)
        assert env.doc().state == "live"  # none of it ended the interview
        await env.clock.advance(40)
        await c.send({"type": "end"})
        await expect_close(c, 1000)
    d = env.doc()
    assert d.state == "ended" and d.duration_s == 40.0


# ---- upstream events ----


async def test_interrupted_clears_speaking_and_tells_the_client(tmp_path, db_factory):
    env = Env(
        tmp_path,
        voice=FixtureVoice([AudioOut(TONE), Interrupted(), TurnComplete()]),
        db_factory=db_factory,
    )
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base)
        await ready(c)
        msgs = await c.drain_json(0.15)
        assert [m["type"] for m in msgs] == ["ai_speaking", "ai_speaking", "interrupted"]
        assert [m.get("on") for m in msgs[:2]] == [True, False]
        await c.ws.close()


class _EndingVoice:
    """Upstream whose event stream just ends (no Closed event), then works on the next open."""

    def __init__(self):
        self.opened = 0

    async def open(self, params):
        self.opened += 1
        n = self.opened

        class S:
            async def send_audio(self, pcm):
                pass

            async def events(self):
                if n == 1:
                    yield AudioOut(TONE)
                    return  # stream ends silently
                while True:
                    await asyncio.sleep(3600)
                    yield TurnComplete()  # pragma: no cover

            async def close(self):
                pass

        return S()


async def test_upstream_stream_ending_without_closed_is_reopened(tmp_path, db_factory):
    voice = _EndingVoice()
    env = Env(tmp_path, voice=voice, db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base)
        await ready(c)
        await c.drain_json(0.15)
        assert voice.opened == 2  # reopened once, client still connected
        assert env.doc().state == "live" and env.doc().disconnected_at is None
        await c.ws.close()


async def test_reopen_that_fails_to_open_ends_with_upstream_unavailable(tmp_path, db_factory):
    voice = SeqVoice(FixtureVoice([AudioOut(TONE), TurnComplete()], fail_events_after=1),
                     FixtureVoice(fail_open=True))  # fmt: skip
    env = Env(tmp_path, voice=voice, db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base)
        await ready(c)
        msgs = await c.drain_json(0.3)
        assert {"type": "error", "code": "upstream_unavailable"} in msgs
    assert len(voice.opened) == 2
    d = env.doc()
    assert d.state == "live" and d.disconnected_at is not None


# ---- state trouble while connected ----


async def test_checkpoint_for_a_deleted_interview_on_client_drop_is_a_noop(
    tmp_path, monkeypatch, db_factory
):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base)
        await ready(c)
        real = voice_service.update_interview_if_conn

        def gone(db, *a, **k):
            raise NotFoundError()

        monkeypatch.setattr(voice_service, "update_interview_if_conn", gone)
        await c.ws.close()
        await asyncio.sleep(0.1)
        monkeypatch.setattr(voice_service, "update_interview_if_conn", real)
    assert env.doc().disconnected_at is None  # nothing written, nothing crashed
    assert env.app.state.voice_connections == {}


async def test_poll_finding_the_interview_gone_closes_not_live(tmp_path, monkeypatch, db_factory):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base)
        await ready(c)

        def gone(db, *a, **k):
            raise NotFoundError()

        monkeypatch.setattr(interview_docs, "get_interview", gone)
        await env.clock.advance(10)
        msgs = await c.drain_json(0.15)
        assert NOT_LIVE in msgs
        await expect_close(c, 4409)


async def test_unexpected_error_in_a_pump_task_surfaces_internal_error(
    tmp_path, monkeypatch, db_factory
):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview()
    async with serve(env.app) as base:
        c = await connect(base)
        await ready(c)

        def boom(db, *a, **k):
            raise RuntimeError("db exploded")

        monkeypatch.setattr(voice_service, "update_interview_if_conn", boom)
        await env.clock.advance(10)  # poll checkpoint hits the failing write
        msgs = await c.drain_json(0.15)
        assert {"type": "error", "code": "internal_error"} in msgs
        await expect_close(c, 1011)
    assert env.voice.sessions[0].close_calls >= 1
    assert env.app.state.voice_connections == {}


# ---- ownership ----


async def test_a_stale_connections_handle_checkpoint_cannot_overwrite_the_new_owner(
    tmp_path, db_factory
):
    env = Env(tmp_path, db_factory=db_factory)
    env.interview(
        state="live", conn_id="new-owner", resumption_handle="new-handle", duration_s=42.0
    )
    assert (
        voice_service.update_interview_if_conn(
            env.db, "alice", "i1", "stale-instance", {"resumption_handle": "old", "duration_s": 1.0}
        )
        is False
    )
    d = env.doc()
    assert d.resumption_handle == "new-handle" and d.duration_s == 42.0
