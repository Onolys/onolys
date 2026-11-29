"""Interview API, state table, usage seam."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from helpers.auth import emulator_token
from helpers.settings import settings_from_env
from onolys_engine import ConfigError

from onolys_api.app import create_app
from onolys_api.config import Settings
from onolys_api.data import docs as data_docs
from onolys_api.data.local_blobs import LocalBlobStore
from onolys_api.data.models import InterviewDoc
from onolys_api.usage import charge
from onolys_api.usage import limits as caps
from onolys_api.voice import interviews
from onolys_api.voice import interviews as voice_interviews
from onolys_api.voice.interviews import settle_interview

pytestmark = pytest.mark.unit


def alice_headers():
    return {"Authorization": "Bearer " + emulator_token('alice')}


def bob_headers():
    return {"Authorization": "Bearer " + emulator_token('bob')}


SCENARIO = "sample-drinking-ambivalent"
NOW = datetime(2026, 11, 21, 12, 0, tzinfo=UTC)


def record_interview_calls(monkeypatch, repo, calls):
    reserve = charge.reserve_usage
    release = charge.release_usage
    create = interviews.create_interview_reserved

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
    monkeypatch.setattr(interviews, "create_interview_reserved", create_interview_reserved)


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
    return data_docs.get_usage_doc(repo, uid, "2026-11-21").interviews


async def create(api, headers=None, **body):
    headers = headers if headers is not None else alice_headers()
    return await api.post("/v1/interviews", headers=headers, json={"scenario_id": SCENARIO, **body})


def set_duration(repo, iid, seconds, uid="alice"):
    data_docs.update_interview(repo, uid, iid, {"duration_s": seconds})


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
    doc = data_docs.get_interview(repo, "alice", b["interview_id"])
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
    data_docs.update_interview(repo, "alice", iid, {"state": "live", "duration_s": 42.5})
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
    assert data_docs.get_interview(repo, "alice", iid).state == "created"  # untouched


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
    again = await api.post(f"/v1/interviews/{iid}/end", headers=alice_headers(), json={"discard": False})
    assert again.json()["state"] == "abandoned"
    again = await api.post(f"/v1/interviews/{iid}/end", headers=alice_headers(), json={"discard": True})
    assert again.json()["state"] == "abandoned"
    assert len([c for c in interview_calls if c[0] == "release"]) == 1
    assert usage(repo) == 0  # never recorded -> under 30 s -> refunded


async def test_lazy_abandon_refund_rule(api, repo):
    short = (await create(api)).json()["interview_id"]  # duration None -> refund
    assert (await create(api)).status_code == 201
    assert data_docs.get_interview(repo, "alice", short).state == "abandoned"
    assert usage(repo) == 1  # short refunded, new one counted
    long_ = [d for d in data_docs.list_open_interviews(repo, "alice")][0]
    data_docs.update_interview(repo, "alice", long_.id, {"state": "live", "duration_s": 200})
    assert (await create(api)).status_code == 201
    assert data_docs.get_interview(repo, "alice", long_.id).state == "abandoned"
    assert usage(repo) == 2  # 200 s stays counted


async def test_lazy_abandon_does_not_touch_other_users_or_settled(interview_calls, api, repo):
    bob = (await create(api, headers=bob_headers())).json()["interview_id"]
    mine = (await create(api)).json()["interview_id"]
    await api.post(f"/v1/interviews/{mine}/end", headers=alice_headers())
    releases = len([c for c in interview_calls if c[0] == "release"])
    assert (await create(api)).status_code == 201
    assert data_docs.get_interview(repo, "bob", bob).state == "created"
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
    data_docs.create_interview(repo,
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
    data_docs.create_interview(repo,
        "alice", "i1",
        InterviewDoc(uid="alice", scenario_id=SCENARIO, voice="Kore", reservation_date=r.date),
    )  # fmt: skip
    settle_interview(repo, s, "alice", "i1", "abandoned", NOW + timedelta(days=1))
    assert data_docs.get_usage_doc(repo, "alice", "2026-11-21").interviews == 0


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
        assert (await api.post(f"/v1/interviews/{iid}/end", headers=alice_headers())).status_code == 200
        assert data_docs.get_interview(repo, "alice", iid).refunded is (i < 3)
        assert usage(repo) == max(0, i + 1 - 3)  # 4th and 5th stay counted


async def test_second_create_while_one_is_open_is_a_conflict_not_a_second_unit(api, repo):
    # a still-open interview is abandoned by the next create; a racing create must not reserve
    first = await create(api)
    assert first.status_code == 201
    data_docs.update_interview(repo, "alice", first.json()["interview_id"], {"state": "live"})
    from onolys_api.usage.limits import LimitDefaults

    doc = InterviewDoc(
        uid="alice", scenario_id=SCENARIO, voice="Kore", reservation_date="2026-11-21"
    )
    out = voice_interviews.create_interview_reserved(repo, "alice", "b" * 32, doc, LimitDefaults(10, 5), 2)
    assert out == "open_exists"
    assert usage(repo) == 1


async def test_create_and_end_store_client_info_on_the_interview(api, repo):
    r = await api.post(
        "/v1/interviews", headers={**alice_headers(), "X-Client-Version": "sha1", "User-Agent": "UA/2"},
        json={"scenario_id": SCENARIO, "client": {"recorder_mime": "audio/mp4"}},
    )  # fmt: skip
    iid = r.json()["interview_id"]
    c = data_docs.get_interview(repo, "alice", iid).client
    assert (c.web_version, c.user_agent, c.recorder_mime) == ("sha1", "UA/2", "audio/mp4")
    e = await api.post(
        f"/v1/interviews/{iid}/end", headers={**alice_headers(), "X-Client-Version": "sha1"},
        json={"client": {"recorder_mime": "audio/webm", "audio_engine": "worklet-1\x00"}},
    )  # fmt: skip
    assert e.status_code == 200
    c = data_docs.get_interview(repo, "alice", iid).client
    assert (c.web_version, c.user_agent) == ("sha1", "UA/2")  # kept
    assert (c.recorder_mime, c.audio_engine) == ("audio/webm", "worklet-1")


async def test_interview_without_client_info_still_works(api, repo):
    iid = (await create(api)).json()["interview_id"]
    assert (await api.post(f"/v1/interviews/{iid}/end", headers=alice_headers())).status_code == 200
    assert (await api.post(f"/v1/interviews/{iid}/end", headers=alice_headers(), json={})).status_code == 200
