"""Practice interview and scenario HTTP endpoints."""

import logging

import httpx
import pytest
from helpers import voice as voice_helpers
from helpers.auth import emulator_token
from helpers.logging import render
from helpers.privacy import find_leaks
from helpers.session_requests import interview
from helpers.voice import NOW, SCENARIO, alice_headers

from onolys_api.app import create_app
from onolys_api.external.voice.provider import build_system_prompt
from onolys_api.flags.service import FlagService
from onolys_api.usage import docs as usage_docs
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import FEATURE_FLAGS_COLLECTION
from onolys_api.voice import docs as interview_docs
from onolys_api.voice import service as voice_service
from onolys_api.voice.docs import InterviewDoc

interview_calls = voice_helpers.interview_calls
repo = voice_helpers.repo
sample = voice_helpers.sample

pytestmark = pytest.mark.unit


def bob_headers():
    return {"Authorization": "Bearer " + emulator_token("bob")}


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


async def test_get_scenarios_public_keys_only(client, sample):
    r = await client.get("/v1/scenarios", headers=alice_headers())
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
    body = (await client.get("/v1/scenarios", headers=alice_headers())).json()
    assert body["voices"] == app.state.voices and len(body["voices"]) > 1
    assert "default_voice" not in body  # one rule: the scenario's voice is the default
    for item in body["scenarios"]:
        assert item["voice"] == app.state.scenarios[item["id"]]["voice"]
        assert item["voice"] in body["voices"]


async def test_get_scenarios_requires_auth(client):
    r = await client.get("/v1/scenarios")
    assert r.status_code == 401


async def test_no_leak_in_responses_or_logs(app, client, sample, caplog):
    """Responses and logs. Relay frames: the relay tests reuse `find_leaks` on every frame."""
    caplog.set_level(logging.DEBUG)
    prompt = build_system_prompt(sample)  # as a relay connection would hold it in memory
    assert prompt
    texts = []
    for path in ("/v1/scenarios", "/v1/healthz", "/v1/openapi.json", "/v1/usage", "/v1/sessions"):
        r = await client.get(path, headers=alice_headers())
        texts.append(r.text)
    bad = await client.get("/v1/scenarios", headers={"Authorization": "Bearer nope"})
    texts.append(bad.text)
    texts.append("\n".join(render(r) for r in caplog.records))
    for t in texts:
        assert find_leaks(t, sample) == []


# ---- feature flag gating ----


def set_flag(app, repo, data):
    """Store the `ai_interview` flag doc and start from an empty flag cache."""
    repo.client.collection(FEATURE_FLAGS_COLLECTION).document("ai_interview").set(data)
    app.state.flags = FlagService(repo, clock=lambda: app.state.clock())


def alice_email():
    import hashlib

    return hashlib.sha256(b"alice").hexdigest() + "@example.org"


async def test_flag_off_blocks_scenarios_and_create_only(interview_calls, api, app, repo):
    iid = (await create(api)).json()["interview_id"]  # an interview that exists before the switch
    interview_docs.update_interview(repo, "alice", iid, {"state": "live", "duration_s": 42.5})
    creates, units = len(interview_calls), usage(repo)
    set_flag(app, repo, {"enabled": False})

    for r in (
        await api.get("/v1/scenarios", headers=alice_headers()),
        await create(api),
    ):
        assert r.status_code == 403
        body = r.json()
        assert body["details"][0]["code"] == "feature_disabled"
        assert body["status"] == 403
        assert "ai_interview" not in r.text and alice_email() not in r.text
    assert len(interview_calls) == creates and usage(repo) == units  # nothing reserved

    # the interview in progress still reads and ends
    got = await api.get(f"/v1/interviews/{iid}", headers=alice_headers())
    assert got.status_code == 200 and got.json()["state"] == "live"
    ended = await api.post(f"/v1/interviews/{iid}/end", headers=alice_headers(), json={})
    assert ended.status_code == 200 and ended.json()["state"] == "ended"


async def test_flag_off_still_answers_401_first(api, app, repo):
    set_flag(app, repo, {"enabled": False})
    assert (await api.get("/v1/scenarios")).status_code == 401
    assert (await api.post("/v1/interviews", json={"scenario_id": SCENARIO})).status_code == 401
    # a validation error does not leak past the gate either
    bad = await api.post("/v1/interviews", headers=alice_headers(), json={})
    assert bad.status_code == 403 and bad.json()["details"][0]["code"] == "feature_disabled"


async def test_users_on_entry_opens_the_gated_routes(api, app, repo):
    set_flag(app, repo, {"enabled": False, "users_on": [alice_email()]})
    assert (await api.get("/v1/scenarios", headers=alice_headers())).status_code == 200
    assert (await create(api)).status_code == 201
    assert (await create(api, headers=bob_headers())).status_code == 403


async def test_users_off_entry_closes_the_gated_routes(api, app, repo):
    set_flag(app, repo, {"users_off": [alice_email()]})
    assert (await api.get("/v1/scenarios", headers=alice_headers())).status_code == 403
    assert (await api.get("/v1/scenarios", headers=bob_headers())).status_code == 200
