"""Voice service: interview API, lifecycle, sweep, scenarios, transactions."""

import copy
import json
import logging
import threading
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from helpers.auth import emulator_token
from helpers.logging import render
from helpers.privacy import find_leaks, secret_strings
from helpers.session_requests import interview
from helpers.settings import settings_from_env
from onolys_engine import ConfigError

from onolys_api.app import create_app
from onolys_api.external.cloud_tasks.queue import InProcessQueue
from onolys_api.external.firestore.store import ConflictError, NotFoundError
from onolys_api.external.gcs.local import LocalBlobStore
from onolys_api.external.voice.provider import build_system_prompt
from onolys_api.rating import docs as rating_docs
from onolys_api.rating.docs import RatingDraftDoc
from onolys_api.sessions import creation as sessions_creation
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.models import SessionDoc, SessionStatusDoc
from onolys_api.tasks.handlers import task_name
from onolys_api.usage import charge
from onolys_api.usage import docs as usage_docs
from onolys_api.usage import limits as caps
from onolys_api.utils.config import Settings
from onolys_api.utils.http import ClientInfo
from onolys_api.voice import docs as interview_docs
from onolys_api.voice import service as voice_service
from onolys_api.voice.docs import InterviewDoc
from onolys_api.voice.service import (
    create_interview,
    end_interview,
    hard_ceiling_s,
    load_scenarios,
    public_view,
    scenarios_dir,
    settle_interview,
    sweep_delay_s,
)

pytestmark = pytest.mark.unit


# --- interviews: Interview API, state table, usage seam.


def alice_headers():
    return {"Authorization": "Bearer " + emulator_token("alice")}


def bob_headers():
    return {"Authorization": "Bearer " + emulator_token("bob")}


SCENARIO = "sample-drinking-ambivalent"
NOW = datetime(2026, 11, 21, 12, 0, tzinfo=UTC)


def record_interview_calls(monkeypatch, repo, calls):
    reserve = charge.reserve_usage
    release = charge.release_usage
    create = voice_service.create_interview_reserved

    def reserve_usage(db, uid, kind, date, defaults, max_active):
        if db is repo:
            calls.append(("reserve", uid, kind, date))
        return reserve(db, uid, kind, date, defaults, max_active)

    def release_usage(db, uid, kind, date, refund, units=1):
        if db is repo:
            calls.append(("release", uid, kind, date, refund))
        return release(db, uid, kind, date, refund, units)

    def create_interview_reserved(db, uid, iid, doc, defaults, max_active):
        out = create(db, uid, iid, doc, defaults, max_active)
        if db is repo and out == "ok":
            calls.append(("create", uid))
        return out

    monkeypatch.setattr(charge, "reserve_usage", reserve_usage)
    monkeypatch.setattr(charge, "release_usage", release_usage)
    monkeypatch.setattr(voice_service, "create_interview_reserved", create_interview_reserved)


@pytest.fixture
def interview_calls():
    return []


@pytest.fixture
def repo(tmp_path, monkeypatch, interview_calls, *, db_factory):
    db = db_factory(LocalBlobStore(tmp_path / "b"))
    record_interview_calls(monkeypatch, db, interview_calls)
    return db


@pytest.fixture
def app(tmp_path, repo):
    a = create_app(
        Settings(
            env="test",
            service_mode="combined",
            ai_cap_day=2,
            voice_url="wss://voice.example",
        ),
        db=repo,
        blobs=repo.blobs,
    )
    a.state.clock = lambda: NOW
    return a


@pytest.fixture
async def api(app):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    ) as c:
        yield c


def usage(repo, uid="alice"):
    return usage_docs.get_usage(repo, uid, "2026-11-21").interviews


async def create(api, headers=None, **body):
    headers = headers if headers is not None else alice_headers()
    return await api.post("/v1/interviews", headers=headers, json={"scenario_id": SCENARIO, **body})


def set_duration(repo, iid, seconds, uid="alice"):
    interview_docs.update_interview(repo, uid, iid, {"duration_s": seconds})


async def test_requires_auth(api):
    assert (await api.post("/v1/interviews", json={"scenario_id": SCENARIO})).status_code == 401
    assert (await api.get("/v1/interviews/x")).status_code == 401
    assert (await api.post("/v1/interviews/x/end")).status_code == 401


async def test_create_reserves_usage_and_creates_doc(interview_calls, api, repo):
    r = await create(api)
    assert r.status_code == 201
    b = r.json()
    assert [c[0] for c in interview_calls] == ["create"]
    assert b["state"] == "created" and b["voice"] == "Kore"  # the scenario's default voice
    assert b["voice_url"] == f"wss://voice.example/v1/voice/{b['interview_id']}"
    assert b["limits"] == {"max_s": 600, "warn_s": 480}
    assert set(b["scenario"]) == {"id", "title", "difficulty", "summary", "language", "voice"}
    assert usage(repo) == 1
    doc = interview_docs.get_interview(repo, "alice", b["interview_id"])
    assert (doc.uid, doc.scenario_id, doc.state, doc.reservation_date) == (
        "alice", SCENARIO, "created", "2026-11-21",
    )  # fmt: skip


async def test_voice_choice_validated_server_side(api, repo):
    ok = await create(api, voice="Puck")
    assert ok.status_code == 201 and ok.json()["voice"] == "Puck"
    bad = await create(api, voice="NotAVoice")
    assert bad.status_code == 422 and bad.json()["details"][0]["code"] == "invalid_parameters"
    unknown = await create(api, scenario_id="nope")
    assert unknown.status_code == 422
    assert usage(repo) == 1  # rejected requests reserved nothing


async def test_response_leaks_no_persona_text(api):
    text = (await create(api)).text
    for hidden in ("hidden_info", "response_rules", "persona", "opening_line", "system_prompt"):
        assert hidden not in text


class _FailingQueue:
    def enqueue(self, *a, **k):
        raise RuntimeError("queue down")


async def test_failed_create_releases_with_refund(interview_calls, api, repo, app):
    app.state.queue = _FailingQueue()
    r = await create(api)
    assert r.status_code == 500
    assert [c[0] for c in interview_calls] == ["create", "release"]
    assert interview_calls[-1][-1] is True  # refund
    assert usage(repo) == 0


async def test_cap_reached_passes_through_and_creates_nothing(interview_calls, api, repo):
    for _ in range(2):  # day cap is 2; 300 s each so lazy abandon keeps them counted
        r = await create(api)
        assert r.status_code == 201
        set_duration(repo, r.json()["interview_id"], 300)
    r = await create(api)
    assert r.status_code == 429
    d = r.json()["details"][0]
    assert d["code"] == "interview_cap_reached" and d["period"] == "day"
    assert len([c for c in interview_calls if c[0] == "create"]) == 2  # none for the refused call
    assert usage(repo) == 2


async def test_get_returns_state_and_elapsed(api, repo):
    iid = (await create(api)).json()["interview_id"]
    interview_docs.update_interview(repo, "alice", iid, {"state": "live", "duration_s": 42.5})
    b = (await api.get(f"/v1/interviews/{iid}", headers=alice_headers())).json()
    assert (b["state"], b["duration_s"], b["interview_id"]) == ("live", 42.5, iid)


async def test_foreign_user_gets_404_everywhere(api, repo):
    iid = (await create(api)).json()["interview_id"]
    for call in (
        api.get(f"/v1/interviews/{iid}", headers=bob_headers()),
        api.post(f"/v1/interviews/{iid}/end", headers=bob_headers(), json={}),
        api.post("/v1/interviews/" + "0" * 32 + "/end", headers=bob_headers(), json={}),
    ):
        r = await call
        assert r.status_code == 404 and r.json()["details"][0]["code"] == "not_found"
    assert interview_docs.get_interview(repo, "alice", iid).state == "created"  # untouched


async def test_end_short_refunds_once_and_is_idempotent(interview_calls, api, repo):
    iid = (await create(api)).json()["interview_id"]
    set_duration(repo, iid, 29)
    for _ in range(3):
        r = await api.post(f"/v1/interviews/{iid}/end", headers=alice_headers(), json={})
        assert r.status_code == 200 and r.json()["state"] == "ended"
    assert [c[-1] for c in interview_calls if c[0] == "release"] == [True]
    assert usage(repo) == 0


async def test_end_long_keeps_the_unit_no_refund(interview_calls, api, repo):
    iid = (await create(api)).json()["interview_id"]
    set_duration(repo, iid, 30)  # exactly the threshold counts
    await api.post(f"/v1/interviews/{iid}/end", headers=alice_headers())  # no body at all
    await api.post(f"/v1/interviews/{iid}/end", headers=alice_headers())
    assert [c[-1] for c in interview_calls if c[0] == "release"] == [False]
    assert usage(repo) == 1


async def test_discard_abandons_and_end_after_discard_changes_nothing(interview_calls, api, repo):
    iid = (await create(api)).json()["interview_id"]
    r = await api.post(f"/v1/interviews/{iid}/end", headers=alice_headers(), json={"discard": True})
    assert r.json()["state"] == "abandoned"
    again = await api.post(
        f"/v1/interviews/{iid}/end", headers=alice_headers(), json={"discard": False}
    )
    assert again.json()["state"] == "abandoned"
    again = await api.post(
        f"/v1/interviews/{iid}/end", headers=alice_headers(), json={"discard": True}
    )
    assert again.json()["state"] == "abandoned"
    assert len([c for c in interview_calls if c[0] == "release"]) == 1
    assert usage(repo) == 0  # never recorded -> under 30 s -> refunded


async def test_lazy_abandon_refund_rule(api, repo):
    short = (await create(api)).json()["interview_id"]  # duration None -> refund
    assert (await create(api)).status_code == 201
    assert interview_docs.get_interview(repo, "alice", short).state == "abandoned"
    assert usage(repo) == 1  # short refunded, new one counted
    long_ = [d for d in interview_docs.list_open_interviews(repo, "alice")][0]
    interview_docs.update_interview(repo, "alice", long_.id, {"state": "live", "duration_s": 200})
    assert (await create(api)).status_code == 201
    assert interview_docs.get_interview(repo, "alice", long_.id).state == "abandoned"
    assert usage(repo) == 2  # 200 s stays counted


async def test_lazy_abandon_does_not_touch_other_users_or_settled(interview_calls, api, repo):
    bob = (await create(api, headers=bob_headers())).json()["interview_id"]
    mine = (await create(api)).json()["interview_id"]
    await api.post(f"/v1/interviews/{mine}/end", headers=alice_headers())
    releases = len([c for c in interview_calls if c[0] == "release"])
    assert (await create(api)).status_code == 201
    assert interview_docs.get_interview(repo, "bob", bob).state == "created"
    assert len([c for c in interview_calls if c[0] == "release"]) == releases  # nothing re-released


@pytest.mark.parametrize(
    "start,to_end,expect",
    [
        ("created", "ended", "ended"), ("live", "ended", "ended"),
        ("created", "abandoned", "abandoned"), ("live", "abandoned", "abandoned"),
        ("ended", "abandoned", "ended"), ("abandoned", "ended", "abandoned"),
        ("uploaded", "ended", "uploaded"), ("uploaded", "abandoned", "uploaded"),
    ],
)  # fmt: skip
def test_state_table(interview_calls, repo, start, to_end, expect):
    s = Settings(env="test")
    interview_docs.create_interview(repo,
        "alice", "i1",
        InterviewDoc(uid="alice", scenario_id=SCENARIO, voice="Kore", state=start,
                     reservation_date="2026-11-21"),
    )  # fmt: skip
    got = settle_interview(repo, s, "alice", "i1", to_end, NOW)
    assert got.state == expect
    released = len([c for c in interview_calls if c[0] == "release"])
    assert released == (1 if start in ("created", "live") else 0)


def test_refund_hits_the_reservation_day_after_rollover(repo):
    s = Settings(env="test", ai_cap_day=5)
    r = caps.reserve(repo, s, "alice", "interview", NOW)
    interview_docs.create_interview(repo,
        "alice", "i1",
        InterviewDoc(uid="alice", scenario_id=SCENARIO, voice="Kore", reservation_date=r.date),
    )  # fmt: skip
    settle_interview(repo, s, "alice", "i1", "abandoned", NOW + timedelta(days=1))
    assert usage_docs.get_usage(repo, "alice", "2026-11-21").interviews == 0


def test_settings_ai_and_voice_url():
    s = settings_from_env({"APP_BASE_URL": "https://app.onolys.com", "ENV": "local"})
    assert (s.ai_max_seconds, s.ai_warn_seconds, s.ai_min_seconds) == (600, 480, 300)
    assert (s.ai_tolerance_seconds, s.ai_abandon_count_seconds) == (30, 30)
    assert (s.ai_reconnect_seconds, s.ai_mic_gate, s.voice_url) == (
        60,
        False,
        "ws://localhost:8081",
    )
    t = settings_from_env({"APP_BASE_URL": "https://app.onolys.com", "ENV": "prod", "GCP_PROJECT": "p", "REGION": "r", "AUTH_PROJECT": "p", "AUDIO_BUCKET": "b", "TASKS_QUEUE": "q", "TASKS_SA": "sa", "WORKER_URL": "https://worker.example", "UID_HMAC_KEY": "k", "VOICE_URL": "wss://v.x", "AI_MIC_GATE": "true",
                           "AI_MAX_SECONDS": "300", "AI_WARN_SECONDS": "200"})  # fmt: skip
    assert (t.voice_url, t.ai_mic_gate, t.ai_max_seconds) == ("wss://v.x", True, 300)
    for bad in (
        {"ENV": "prod", "VOICE_URL": "ws://insecure"},
        {"VOICE_URL": "wss://x/"},
        {"AI_MIC_GATE": "maybe"},
        {"AI_MAX_SECONDS": "x"},
        {"AI_WARN_SECONDS": "600"},
        {"AI_ABANDON_COUNT_SECONDS": "-1"},
    ):
        with pytest.raises(ConfigError):
            settings_from_env(bad)


async def test_short_interview_refunds_are_capped_per_day(api, repo):
    """Only the first 3 short (<30 s) interviews of a user per day get the unit back."""
    for i in range(5):
        iid = (await create(api)).json()["interview_id"]
        assert (
            await api.post(f"/v1/interviews/{iid}/end", headers=alice_headers())
        ).status_code == 200
        assert interview_docs.get_interview(repo, "alice", iid).refunded is (i < 3)
        assert usage(repo) == max(0, i + 1 - 3)  # 4th and 5th stay counted


async def test_second_create_while_one_is_open_is_a_conflict_not_a_second_unit(api, repo):
    # a still-open interview is abandoned by the next create; a racing create must not reserve
    first = await create(api)
    assert first.status_code == 201
    interview_docs.update_interview(repo, "alice", first.json()["interview_id"], {"state": "live"})
    from onolys_api.usage.limits import LimitDefaults

    doc = InterviewDoc(
        uid="alice", scenario_id=SCENARIO, voice="Kore", reservation_date="2026-11-21"
    )
    out = voice_service.create_interview_reserved(
        repo, "alice", "b" * 32, doc, LimitDefaults(10, 5), 2
    )
    assert out == "open_exists"
    assert usage(repo) == 1


async def test_create_and_end_store_client_info_on_the_interview(api, repo):
    r = await api.post(
        "/v1/interviews", headers={**alice_headers(), "X-Client-Version": "sha1", "User-Agent": "UA/2"},
        json={"scenario_id": SCENARIO, "client": {"recorder_mime": "audio/mp4"}},
    )  # fmt: skip
    iid = r.json()["interview_id"]
    c = interview_docs.get_interview(repo, "alice", iid).client
    assert (c.web_version, c.user_agent, c.recorder_mime) == ("sha1", "UA/2", "audio/mp4")
    e = await api.post(
        f"/v1/interviews/{iid}/end", headers={**alice_headers(), "X-Client-Version": "sha1"},
        json={"client": {"recorder_mime": "audio/webm", "audio_engine": "worklet-1\x00"}},
    )  # fmt: skip
    assert e.status_code == 200
    c = interview_docs.get_interview(repo, "alice", iid).client
    assert (c.web_version, c.user_agent) == ("sha1", "UA/2")  # kept
    assert (c.recorder_mime, c.audio_engine) == ("audio/webm", "worklet-1")


async def test_interview_without_client_info_still_works(api, repo):
    iid = (await create(api)).json()["interview_id"]
    assert (await api.post(f"/v1/interviews/{iid}/end", headers=alice_headers())).status_code == 200
    assert (
        await api.post(f"/v1/interviews/{iid}/end", headers=alice_headers(), json={})
    ).status_code == 200


# --- interview_sweep: Delayed `interview-sweep` task and the single refund routine.


class RecordingQueue(InProcessQueue):
    def __init__(self):
        super().__init__()
        self.delays: list[float] = []

    def enqueue(self, payload, delay_s=0.0):
        self.delays.append(delay_s)
        super().enqueue(payload, delay_s)


@pytest.fixture
def sweep_app(tmp_path, repo):
    a = create_app(
        Settings(
            env="test", service_mode="combined", ai_cap_day=5,
            voice_url="wss://voice.example",
        ),
        db=repo,
        blobs=repo.blobs,
    )  # fmt: skip
    a.state.now = [NOW]
    a.state.clock = lambda: a.state.now[0]
    a.state.queue = RecordingQueue()
    a.state.runner.queue = a.state.queue
    a.state.queue.bind(lambda p, retry: a.state.runner.handle(p, retry).status_code)
    return a


@pytest.fixture
async def sweep_api(sweep_app):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=sweep_app, raise_app_exceptions=False),
        base_url="http://t",
    ) as c:
        yield c


async def sweep_create(sweep_api):
    r = await sweep_api.post(
        "/v1/interviews", headers=alice_headers(), json={"scenario_id": SCENARIO}
    )
    assert r.status_code == 201
    return r.json()["interview_id"]


def releases(interview_calls):
    return [c[-1] for c in interview_calls if c[0] == "release"]


async def test_create_enqueues_one_sweep_at_max_plus_reconnect_plus_60(sweep_api, sweep_app):
    iid = await sweep_create(sweep_api)
    q = sweep_app.state.queue
    assert q.delays == [600 + 60 + 60] == [sweep_delay_s(sweep_app.state.settings)]
    assert [(p.kind, p.uid, p.sid) for p in q.pending] == [("interview-sweep", "alice", iid)]


async def test_sweep_abandons_stuck_interview_and_refunds_when_short(
    interview_calls, sweep_api, sweep_app, repo
):
    iid = await sweep_create(sweep_api)
    interview_docs.update_interview(repo, "alice", iid, {"state": "live", "duration_s": 20})
    sweep_app.state.queue.drain()
    assert interview_docs.get_interview(repo, "alice", iid).state == "abandoned"
    assert releases(interview_calls) == [True]
    assert usage_docs.get_usage(repo, "alice", "2026-11-21").interviews == 0


async def _setup_live(sweep_api, sweep_app, repo, at_s, **fields):
    """A `live` interview whose sweep fires `at_s` seconds after sweep_create."""
    iid = await sweep_create(sweep_api)
    interview_docs.update_interview(repo, "alice", iid, {"state": "live", "duration_s": 200.0, **fields})
    sweep_app.state.now[0] = NOW + timedelta(seconds=at_s)
    sweep_app.state.queue.pending.clear()
    return iid


async def test_sweep_rechecks_a_connected_interview_with_a_fresh_checkpoint(
    interview_calls, sweep_api, sweep_app, repo
):
    iid = await _setup_live(sweep_api, sweep_app, repo, 720, seen_at=NOW + timedelta(seconds=700))
    from onolys_api.external.cloud_tasks.queue import TaskPayload

    sweep = TaskPayload(kind="interview-sweep", uid="alice", sid=iid)
    assert sweep_app.state.runner.handle(sweep).status_code == 200
    assert (
        interview_docs.get_interview(repo, "alice", iid).state == "live"
        and releases(interview_calls) == []
    )
    nxt = sweep_app.state.queue.pending
    assert [(p.kind, p.sid, p.n) for p in nxt] == [("interview-sweep", iid, 1)]
    assert sweep_app.state.queue.delays[-1] == 120


async def test_sweep_rechecks_a_disconnected_interview_inside_the_reconnect_window(
    sweep_api, sweep_app, repo
):
    iid = await _setup_live(
        sweep_api, sweep_app, repo, 720, seen_at=NOW + timedelta(seconds=650),
        disconnected_at=NOW + timedelta(seconds=700),
    )  # fmt: skip
    from onolys_api.external.cloud_tasks.queue import TaskPayload

    sweep_app.state.runner.handle(TaskPayload(kind="interview-sweep", uid="alice", sid=iid))
    assert interview_docs.get_interview(repo, "alice", iid).state == "live"
    assert len(sweep_app.state.queue.pending) == 1


async def test_sweep_abandons_a_live_interview_whose_checkpoint_went_stale(
    interview_calls, sweep_api, sweep_app, repo
):
    iid = await _setup_live(sweep_api, sweep_app, repo, 720, seen_at=NOW + timedelta(seconds=300))
    from onolys_api.external.cloud_tasks.queue import TaskPayload

    sweep_app.state.runner.handle(TaskPayload(kind="interview-sweep", uid="alice", sid=iid))
    assert interview_docs.get_interview(repo, "alice", iid).state == "abandoned"
    assert sweep_app.state.queue.pending == [] and releases(interview_calls) == [False]


async def test_sweep_abandons_a_disconnected_interview_past_the_reconnect_window(
    sweep_api, sweep_app, repo
):
    iid = await _setup_live(
        sweep_api, sweep_app, repo, 900, seen_at=NOW + timedelta(seconds=300),
        disconnected_at=NOW + timedelta(seconds=300),
    )  # fmt: skip
    from onolys_api.external.cloud_tasks.queue import TaskPayload

    sweep_app.state.runner.handle(TaskPayload(kind="interview-sweep", uid="alice", sid=iid))
    d = interview_docs.get_interview(repo, "alice", iid)
    assert d.state == "ended"  # it went live and has real recorded time: linkable, like the relay


async def test_sweep_abandons_a_never_live_stale_interview_still(sweep_api, sweep_app, repo):
    from onolys_api.external.cloud_tasks.queue import TaskPayload

    iid = await sweep_create(sweep_api)
    sweep_app.state.queue.pending.clear()
    sweep_app.state.now[0] = NOW + timedelta(seconds=hard_ceiling_s(sweep_app.state.settings))
    sweep_app.state.runner.handle(TaskPayload(kind="interview-sweep", uid="alice", sid=iid))
    assert interview_docs.get_interview(repo, "alice", iid).state == "abandoned"


async def test_sweep_ceiling_for_a_live_interview_counts_from_live_at(sweep_api, sweep_app, repo):
    from onolys_api.external.cloud_tasks.queue import TaskPayload

    at = hard_ceiling_s(sweep_app.state.settings) - 100
    live_at = NOW + timedelta(seconds=1000)  # started long after the picker opened
    iid = await _setup_live(
        sweep_api,
        sweep_app,
        repo,
        at + 1000,
        seen_at=NOW + timedelta(seconds=at + 995),
        live_at=live_at,
    )  # past sweep_create + ceiling, but only `at` seconds since live_at
    sweep_app.state.runner.handle(TaskPayload(kind="interview-sweep", uid="alice", sid=iid))
    assert interview_docs.get_interview(repo, "alice", iid).state == "live"
    assert len(sweep_app.state.queue.pending) == 1
    sweep_app.state.now[0] = live_at + timedelta(seconds=hard_ceiling_s(sweep_app.state.settings))
    sweep_app.state.runner.handle(TaskPayload(kind="interview-sweep", uid="alice", sid=iid, n=1))
    assert interview_docs.get_interview(repo, "alice", iid).state == "abandoned"


async def test_sweep_rechecks_a_not_yet_connected_interview_then_abandons_at_the_ceiling(
    interview_calls, sweep_api, sweep_app, repo
):
    from onolys_api.external.cloud_tasks.queue import TaskPayload

    iid = await sweep_create(sweep_api)
    sweep_app.state.queue.pending.clear()
    sweep_app.state.now[0] = NOW + timedelta(seconds=720)
    sweep_app.state.runner.handle(TaskPayload(kind="interview-sweep", uid="alice", sid=iid))
    assert interview_docs.get_interview(repo, "alice", iid).state == "created"
    assert len(sweep_app.state.queue.pending) == 1
    sweep_app.state.now[0] = NOW + timedelta(seconds=hard_ceiling_s(sweep_app.state.settings))
    sweep_app.state.runner.handle(TaskPayload(kind="interview-sweep", uid="alice", sid=iid, n=1))
    assert interview_docs.get_interview(repo, "alice", iid).state == "abandoned"
    assert releases(interview_calls) == [True]  # never connected: refundable


async def test_sweep_hard_ceiling_beats_a_fresh_checkpoint(sweep_api, sweep_app, repo):
    from onolys_api.external.cloud_tasks.queue import TaskPayload

    at = hard_ceiling_s(sweep_app.state.settings)
    iid = await _setup_live(sweep_api, sweep_app, repo, at, seen_at=NOW + timedelta(seconds=at - 5))
    sweep_app.state.runner.handle(TaskPayload(kind="interview-sweep", uid="alice", sid=iid, n=5))
    assert interview_docs.get_interview(repo, "alice", iid).state == "abandoned"


async def test_sweep_keeps_the_unit_at_or_above_threshold(
    interview_calls, sweep_api, sweep_app, repo
):
    iid = await sweep_create(sweep_api)
    interview_docs.update_interview(repo, "alice", iid, {"state": "live", "duration_s": 30})
    sweep_app.state.queue.drain()
    assert interview_docs.get_interview(repo, "alice", iid).state == "abandoned"
    assert releases(interview_calls) == [False]
    assert usage_docs.get_usage(repo, "alice", "2026-11-21").interviews == 1


async def test_sweep_is_idempotent_on_redelivery(interview_calls, sweep_api, sweep_app, repo):
    await sweep_create(sweep_api)
    payload = sweep_app.state.queue.pending[0]
    sweep_app.state.now[0] = NOW + timedelta(seconds=hard_ceiling_s(sweep_app.state.settings))
    for _ in range(3):
        assert sweep_app.state.runner.handle(payload).status_code == 200
    assert releases(interview_calls) == [True]


async def test_sweep_is_a_noop_on_an_already_ended_interview(
    interview_calls, sweep_api, sweep_app, repo
):
    iid = await sweep_create(sweep_api)
    interview_docs.update_interview(repo, "alice", iid, {"duration_s": 300})
    await sweep_api.post(f"/v1/interviews/{iid}/end", headers=alice_headers())
    before = list(interview_calls)
    sweep_app.state.queue.drain()
    assert interview_docs.get_interview(repo, "alice", iid).state == "ended"
    assert interview_calls == before  # no release, no write


async def test_sweep_of_a_deleted_or_missing_interview_is_2xx(sweep_api, sweep_app):
    await sweep_create(sweep_api)
    payload = sweep_app.state.queue.pending[0].model_copy(update={"sid": "nope"})
    res = sweep_app.state.runner.handle(payload)
    assert (res.status_code, res.outcome) == (200, "gone")


@pytest.mark.parametrize("path", ["end", "discard", "lazy", "sweep"])
@pytest.mark.parametrize("duration,refund", [(None, True), (29.9, True), (30, False), (400, False)])
async def test_refund_once_under_threshold_across_all_four_paths(
    interview_calls, sweep_api, sweep_app, repo, path, duration, refund
):
    iid = await sweep_create(sweep_api)
    if duration is not None:
        interview_docs.update_interview(repo, "alice", iid, {"duration_s": duration})
    if path == "end":
        await sweep_api.post(f"/v1/interviews/{iid}/end", headers=alice_headers())
    elif path == "discard":
        await sweep_api.post(
            f"/v1/interviews/{iid}/end", headers=alice_headers(), json={"discard": True}
        )
    elif path == "lazy":
        await sweep_create(sweep_api)  # abandons the first
    elif path == "sweep":
        sweep_app.state.now[0] = NOW + timedelta(seconds=hard_ceiling_s(sweep_app.state.settings))
    for _ in range(2):  # the sweep (after any path) never refunds a second time
        res = sweep_app.state.runner.handle(sweep_app.state.queue.pending[0])
        assert res.status_code == 200
    first = [c for c in interview_calls if c[0] == "release"]
    assert [c[-1] for c in first] == [refund]


async def test_enqueue_failure_fails_create_with_refund_and_no_interview(
    interview_calls, sweep_api, sweep_app, repo
):
    def boom(payload, delay_s=0.0):
        raise RuntimeError("queue down")

    sweep_app.state.queue.enqueue = boom
    r = await sweep_api.post(
        "/v1/interviews", headers=alice_headers(), json={"scenario_id": SCENARIO}
    )
    assert r.status_code == 500
    assert [c[0] for c in interview_calls] == ["create", "release"] and releases(
        interview_calls
    ) == [True]
    assert usage_docs.get_usage(repo, "alice", "2026-11-21").interviews == 0
    assert interview_docs.list_open_interviews(repo, "alice") == []


# --- lifecycle: Practice interview use cases accept explicit inputs without an HTTP request.


def test_create_and_end_keep_client_provenance_and_refund_once(repo):
    settings = Settings(env="test")
    now = datetime(2026, 11, 21, 12, tzinfo=UTC)
    queue = InProcessQueue(task_name_fn=task_name)
    doc = create_interview(
        repo,
        settings,
        {"sample": {"voice": "Kore"}},
        ["Kore"],
        queue,
        "alice",
        "sample",
        None,
        ClientInfo(web_version="build1", user_agent="browser1"),
        lambda: now,
    )
    assert (doc.uid, doc.scenario_id, doc.voice, doc.reservation_date) == (
        "alice",
        "sample",
        "Kore",
        "2026-11-21",
    )
    (sweep,) = queue.pending
    assert sweep.kind == "interview-sweep" and sweep.sid == doc.id

    def settle_time():
        # The refund time is sampled after persisting the end call's recorder details.
        assert interview_docs.get_interview(repo, "alice", doc.id).client.recorder_mime == "audio/webm"
        return now + timedelta(seconds=3)

    ended = end_interview(
        repo,
        settings,
        "alice",
        doc.id,
        False,
        ClientInfo(web_version="build2", user_agent="browser2", recorder_mime="audio/webm"),
        settle_time,
    )
    assert ended.refunded and ended.state == "ended"
    assert ended.client.web_version == "build1" and ended.client.user_agent == "browser1"
    assert ended.client.recorder_mime == "audio/webm"
    end_interview(repo, settings, "alice", doc.id, False, ClientInfo(), lambda: now)
    usage = usage_docs.get_usage(repo, "alice", "2026-11-21")
    assert (usage.interviews, usage.interview_refunds) == (0, 1)


# --- end_idempotency: End idempotency.


async def test_second_end_returns_the_same_success(api, repo):
    iid = interview(repo, state="live")
    a = await api.post(
        f"/v1/interviews/{iid}/end", headers=alice_headers(), json={"discard": False}
    )
    b = await api.post(
        f"/v1/interviews/{iid}/end", headers=alice_headers(), json={"discard": False}
    )
    assert a.status_code == b.status_code == 200
    assert a.json() == b.json() and b.json()["state"] == "ended"


# --- scenarios: Scenario schema + loader + `GET /scenarios` + persona prompt + leak scan.


def auth_headers():
    return {"Authorization": "Bearer " + emulator_token("alice")}


VOICES = ["Kore", "Puck"]


@pytest.fixture
def sample() -> dict:
    return load_scenarios()["sample-drinking-ambivalent"]


def _dir_with(tmp_path: Path, mutate) -> Path:
    src = scenarios_dir()
    (tmp_path / "scenario.schema.json").write_text((src / "scenario.schema.json").read_text())
    sc = copy.deepcopy(json.loads((src / "sample-drinking-ambivalent.json").read_text()))
    mutate(sc)
    (tmp_path / "bad.json").write_text(json.dumps(sc))
    return tmp_path


def test_sample_validates_and_voice_is_configured(sample):
    assert sample["language"] == "en-US" and sample["voice"] == "Kore"
    assert set(sample["public"]) == {"title", "difficulty", "summary"}


@pytest.mark.parametrize(
    "mutate",
    [
        lambda sc: sc.pop("hidden_info"),
        lambda sc: sc.update(response_rules=[]),
        lambda sc: sc.update(difficulty="impossible"),
        lambda sc: sc.update(extra="x"),
        lambda sc: sc.update(voice="NotAVoice"),
    ],
)
def test_invalid_scenario_fails_load(tmp_path, mutate):
    with pytest.raises(ConfigError):
        load_scenarios(_dir_with(tmp_path, mutate), voices=VOICES)


def test_invalid_scenario_fails_app_start(tmp_path, settings, monkeypatch):
    bad = _dir_with(tmp_path, lambda sc: sc.pop("opening_line"))
    monkeypatch.setattr("onolys_api.voice.service.scenarios_dir", lambda: bad)
    with pytest.raises(ConfigError):
        create_app(settings)


def test_load_error_has_no_content(tmp_path):
    d = _dir_with(tmp_path, lambda sc: sc.update(opening_line=""))
    with pytest.raises(ConfigError) as e:
        load_scenarios(d, voices=VOICES)
    assert "/opening_line" in str(e.value)


async def test_get_scenarios_public_keys_only(client, sample):
    r = await client.get("/v1/scenarios", headers=auth_headers())
    assert r.status_code == 200
    items = r.json()["scenarios"]
    assert items
    assert all(set(item) == {"id", "title", "difficulty", "summary", "language", "voice"} for item in items)

    def keys(o):
        if isinstance(o, dict):
            for k, v in o.items():
                yield k
                yield from keys(v)
        elif isinstance(o, list):
            for v in o:
                yield from keys(v)

    assert not {"persona", "hidden_info", "response_rules"} & set(keys(r.json()))
    assert find_leaks(r.text, sample) == []


async def test_get_scenarios_exposes_allowed_voices_and_each_scenarios_voice(client, app):
    body = (await client.get("/v1/scenarios", headers=auth_headers())).json()
    assert body["voices"] == app.state.voices and len(body["voices"]) > 1
    assert "default_voice" not in body  # one rule: the scenario's voice is the default
    for item in body["scenarios"]:
        assert item["voice"] == app.state.scenarios[item["id"]]["voice"]
        assert item["voice"] in body["voices"]


async def test_get_scenarios_requires_auth(client):
    r = await client.get("/v1/scenarios")
    assert r.status_code == 401


def test_prompt_contains_hidden_info_rules_and_opening_line(sample):
    p = build_system_prompt(sample)
    assert sample["hidden_info"] in p
    assert sample["opening_line"] in p
    assert all(r in p for r in sample["response_rules"])
    assert sample["persona"]["name"] in p
    assert sample["change_goal"] in p
    assert "Never break character" in p


def test_leak_scan_detects_leaks(sample):
    assert find_leaks("the prompt: " + build_system_prompt(sample), sample)
    assert find_leaks("She nearly hit a cyclist", sample)
    assert find_leaks("Hello, what brings you here?", sample) == []
    assert len(secret_strings(sample)) > 5


async def test_no_leak_in_responses_or_logs(app, client, sample, caplog):
    """Responses and logs. Relay frames: the relay tests reuse `find_leaks` on every frame."""
    caplog.set_level(logging.DEBUG)
    prompt = build_system_prompt(sample)  # as a relay connection would hold it in memory
    assert prompt
    texts = []
    for path in ("/v1/scenarios", "/v1/healthz", "/v1/openapi.json", "/v1/usage", "/v1/sessions"):
        r = await client.get(path, headers=auth_headers())
        texts.append(r.text)
    bad = await client.get("/v1/scenarios", headers={"Authorization": "Bearer nope"})
    texts.append(bad.text)
    texts.append("\n".join(render(r) for r in caplog.records))
    for t in texts:
        assert find_leaks(t, sample) == []


# --- scenario_loader_errors: load_scenarios error paths: unreadable schema, bad JSON, duplicate id, empty dir.

VOICES = ["Kore", "Puck"]


def _sample() -> dict:
    return json.loads((scenarios_dir() / "sample-drinking-ambivalent.json").read_text())


def _dir(tmp_path: Path, *, schema: bool = True) -> Path:
    if schema:
        (tmp_path / "scenario.schema.json").write_text(
            (scenarios_dir() / "scenario.schema.json").read_text()
        )
    return tmp_path


def test_missing_schema_is_config_error(tmp_path):
    with pytest.raises(ConfigError, match="schema unreadable"):
        load_scenarios(_dir(tmp_path, schema=False), voices=VOICES)


def test_malformed_schema_is_config_error(tmp_path):
    (tmp_path / "scenario.schema.json").write_text("{not json")
    with pytest.raises(ConfigError, match="schema unreadable"):
        load_scenarios(tmp_path, voices=VOICES)


def test_malformed_scenario_json_names_file_only(tmp_path):
    d = _dir(tmp_path)
    (d / "broken.json").write_text('{"persona": "SECRET-PERSONA-TEXT"')
    with pytest.raises(ConfigError) as e:
        load_scenarios(d, voices=VOICES)
    assert "broken.json" in str(e.value)
    assert "SECRET-PERSONA-TEXT" not in str(e.value)


def test_duplicate_scenario_id_rejected(tmp_path):
    d = _dir(tmp_path)
    sc = _sample()
    (d / "a.json").write_text(json.dumps(sc))
    (d / "b.json").write_text(json.dumps(copy.deepcopy(sc)))
    with pytest.raises(ConfigError, match=r"b\.json: duplicate id"):
        load_scenarios(d, voices=VOICES)


def test_voice_not_in_allowed_list_rejected(tmp_path):
    d = _dir(tmp_path)
    (d / "a.json").write_text(json.dumps(_sample()))
    with pytest.raises(ConfigError, match="not a configured voice"):
        load_scenarios(d, voices=["SomeoneElse"])


def test_directory_with_only_schema_has_no_scenarios(tmp_path):
    with pytest.raises(ConfigError, match="no scenarios found"):
        load_scenarios(_dir(tmp_path), voices=VOICES)


def test_valid_dir_loads_by_id_and_schema_file_is_not_a_scenario(tmp_path):
    d = _dir(tmp_path)
    sc = _sample()
    (d / "a.json").write_text(json.dumps(sc))
    assert list(load_scenarios(d, voices=VOICES)) == [sc["id"]]


def test_public_view_has_only_public_fields():
    sc = _sample()
    view = public_view(sc)
    assert set(view) == {"id", "title", "difficulty", "summary", "language", "voice"}
    assert view["title"] == sc["public"]["title"]


# --- transactions: Practice interview ownership, atomic transitions and usage reservations.


def _iv(uid="alice", state="created", **kw):
    return InterviewDoc(
        uid=uid, scenario_id="s1", voice="Kore", state=state, reservation_date="2026-11-21", **kw
    )


def test_interview_create_get_owner_only(repo):
    alice, bob, nobody = (f"{n}-{uuid.uuid4().hex[:8]}" for n in ("alice", "bob", "nobody"))
    i1, i2, a1, a2, a3, b1 = (uuid.uuid4().hex for _ in range(6))
    interview_docs.create_interview(repo, alice, i1, _iv(alice))
    got = interview_docs.get_interview(repo, alice, i1)
    assert (got.id, got.uid, got.state, got.voice, got.duration_s) == (
        i1, alice, "created", "Kore", None,
    )  # fmt: skip
    with pytest.raises(ConflictError):
        interview_docs.create_interview(repo, alice, i1, _iv(alice))
    with pytest.raises(NotFoundError):
        interview_docs.get_interview(repo, bob, i1)  # foreign id looks like a missing one
    with pytest.raises(NotFoundError):
        interview_docs.get_interview(repo, alice, "nope")
    with pytest.raises(ValueError):
        interview_docs.create_interview(repo, bob, i2, _iv(alice))


def test_interview_update_if_conn_writes_only_for_the_lease_holder(repo):
    alice, bob = (f"{n}-{uuid.uuid4().hex[:8]}" for n in ("alice", "bob"))
    i1 = uuid.uuid4().hex
    interview_docs.create_interview(
        repo, alice, i1, _iv(alice, state="live", conn_id="c1", duration_s=5.0)
    )
    assert (
        voice_service.update_interview_if_conn(repo, alice, i1, "c2", {"duration_s": 99.0}) is False
    )
    assert (
        interview_docs.get_interview(repo, alice, i1).duration_s == 5.0
    )  # a stale connection wrote nothing
    assert (
        voice_service.update_interview_if_conn(repo, alice, i1, "c1", {"duration_s": 9.0}) is True
    )
    got = interview_docs.get_interview(repo, alice, i1)
    assert (got.duration_s, got.conn_id, got.state) == (9.0, "c1", "live")  # merge, not replace
    with pytest.raises(NotFoundError):
        voice_service.update_interview_if_conn(
            repo, bob, i1, "c1", {"duration_s": 1.0}
        )  # foreign id
    with pytest.raises(NotFoundError):
        voice_service.update_interview_if_conn(repo, alice, "nope", "c1", {"duration_s": 1.0})


def test_interview_list_open_is_uid_scoped_and_state_filtered(repo):
    alice, bob, nobody = (f"{n}-{uuid.uuid4().hex[:8]}" for n in ("alice", "bob", "nobody"))
    i1, i2, a1, a2, a3, b1 = (uuid.uuid4().hex for _ in range(6))
    interview_docs.create_interview(repo, alice, a1, _iv(alice))
    interview_docs.create_interview(repo, alice, a2, _iv(alice, state="live"))
    interview_docs.create_interview(repo, alice, a3, _iv(alice, state="ended"))
    interview_docs.create_interview(repo, bob, b1, _iv(bob))
    assert sorted(d.id for d in interview_docs.list_open_interviews(repo, alice)) == sorted([a1, a2])
    assert interview_docs.list_open_interviews(repo, nobody) == []


def test_interview_transition_settles_once_and_guards_owner(repo):
    alice, bob, nobody = (f"{n}-{uuid.uuid4().hex[:8]}" for n in ("alice", "bob", "nobody"))
    i1, i2, a1, a2, a3, b1 = (uuid.uuid4().hex for _ in range(6))
    interview_docs.create_interview(repo, alice, i1, _iv(alice))
    interview_docs.update_interview(repo, alice, i1, {"state": "live", "duration_s": 42.0})
    at = datetime(2026, 11, 21, 12, 0, tzinfo=UTC)
    won = voice_service.transition_interview(
        repo, alice, i1, ("created", "live"), "ended", {"ended_at": at}
    )
    assert won is not None and (won.state, won.duration_s, won.ended_at) == ("ended", 42.0, at)
    assert (
        voice_service.transition_interview(repo, alice, i1, ("created", "live"), "abandoned")
        is None
    )
    assert interview_docs.get_interview(repo, alice, i1).state == "ended"
    up = voice_service.transition_interview(repo, alice, i1, ("ended", "abandoned"), "uploaded")
    assert up is not None and up.state == "uploaded"
    with pytest.raises(NotFoundError):
        voice_service.transition_interview(repo, bob, i1, ("uploaded",), "ended")
    with pytest.raises(NotFoundError):
        interview_docs.update_interview(repo, bob, i1, {"duration_s": 1.0})


def test_interview_transition_stores_refunded_and_blocks_linking(repo):
    alice = f"alice-{uuid.uuid4().hex[:8]}"
    short, long_, stale = (uuid.uuid4().hex for _ in range(3))
    t0 = datetime(2026, 11, 21, 12, 0, tzinfo=UTC)
    interview_docs.create_interview(repo, alice, short, _iv(alice))  # never live: 0 s
    interview_docs.create_interview(
        repo, alice, long_, _iv(alice, state="live", duration_s=40.0, disconnected_at=t0)
    )
    interview_docs.create_interview(
        repo, alice, stale, _iv(alice, state="live", duration_s=20.0, seen_at=t0)
    )
    now = t0 + timedelta(seconds=15)
    rule = (now, 30.0, 3)
    assert voice_service.transition_interview(
        repo, alice, short, ("created", "live"), "ended", None, rule
    ).refunded
    assert not voice_service.transition_interview(
        repo, alice, long_, ("created", "live"), "ended", None, rule
    ).refunded
    # connected relay: 20 s recorded + 15 s since the last checkpoint = 35 s -> not refunded
    assert not voice_service.transition_interview(
        repo, alice, stale, ("created", "live"), "ended", None, rule
    ).refunded
    assert interview_docs.get_interview(repo, alice, short).refunded is True

    def link(interview, sid):
        return sessions_creation.create_session_for_interview(repo,
            alice, interview, sid, SessionDoc(uid=alice, interview_id=interview),
            SessionStatusDoc(uid=alice), RatingDraftDoc(card={}),
        )  # fmt: skip

    assert link(short, uuid.uuid4().hex) == "refunded"
    assert link(long_, uuid.uuid4().hex) == "linked"


def test_create_session_for_interview_links_atomically_once(repo):
    alice, bob = (f"{n}-{uuid.uuid4().hex[:8]}" for n in ("alice", "bob"))
    iid, sid, sid2, early = (uuid.uuid4().hex for _ in range(4))
    interview_docs.create_interview(repo, alice, iid, _iv(alice, state="ended"))
    interview_docs.create_interview(repo, alice, early, _iv(alice, state="live"))

    def link(uid, interview, session_id):
        return sessions_creation.create_session_for_interview(repo,
            uid, interview, session_id,
            SessionDoc(uid=uid, interview_id=interview), SessionStatusDoc(uid=uid),
            RatingDraftDoc(card={"change_goal": "g"}),
        )  # fmt: skip

    with pytest.raises(NotFoundError):
        link(bob, iid, sid)  # foreign interview
    assert link(alice, early, sid) == "not_ended"
    with pytest.raises(NotFoundError):
        sessions_docs.get_session(repo, alice, sid)  # nothing was written
    assert link(alice, iid, sid) == "linked"
    assert interview_docs.get_interview(repo, alice, iid).session_id == sid
    assert sessions_docs.get_session(repo, alice, sid).interview_id == iid
    assert rating_docs.get_rating_draft(repo, alice, sid).card == {"change_goal": "g"}
    assert link(alice, iid, sid2) == "already_linked"
    with pytest.raises(NotFoundError):
        sessions_docs.get_session(repo, alice, sid2)


def test_concurrent_interview_creates_reserve_exactly_once(repo):
    from concurrent.futures import ThreadPoolExecutor

    from onolys_api.usage.limits import LimitDefaults

    alice = f"alice-{uuid.uuid4().hex[:8]}"
    d = LimitDefaults(10, 5)
    day = "2026-11-21"

    barrier = threading.Barrier(2)

    def go(_):
        barrier.wait(timeout=30)
        doc = _iv(alice)
        return voice_service.create_interview_reserved(repo, alice, uuid.uuid4().hex, doc, d, 2)

    with ThreadPoolExecutor(2) as ex:
        outs = list(ex.map(go, range(2)))
    assert sorted(outs) == ["ok", "open_exists"]
    assert len(interview_docs.list_open_interviews(repo, alice)) == 1
    assert usage_docs.get_usage(repo, alice, day).interviews == 1
    # a capped user: nothing written
    bob = f"bob-{uuid.uuid4().hex[:8]}"
    assert voice_service.create_interview_reserved(repo, bob, uuid.uuid4().hex, _iv(bob),
                                          LimitDefaults(10, 0), 2) == "day_cap"  # fmt: skip
    assert interview_docs.list_open_interviews(repo, bob) == []


def test_interview_refund_cap_counts_on_the_reservation_day(repo):
    alice = f"alice-{uuid.uuid4().hex[:8]}"
    now = datetime(2026, 11, 21, 12, 0, tzinfo=UTC)
    got = []
    for _ in range(4):
        iid = uuid.uuid4().hex
        interview_docs.create_interview(repo, alice, iid, _iv(alice))
        done = voice_service.transition_interview(
            repo, alice, iid, ("created", "live"), "abandoned", None, (now, 30.0, 3)
        )
        got.append(done.refunded)
    assert got == [True, True, True, False]
    assert usage_docs.get_usage(repo, alice, "2026-11-21").interview_refunds == 3
