"""Session link + validate rules for AI interviews."""


import httpx
import pytest
from helpers.audio import MAGIC, StubTools, alice_headers

from onolys_api.app import create_app
from onolys_api.audio.ffmpeg import ProbeResult
from onolys_api.external.firestore.store import NotFoundError
from onolys_api.sessions import creation as sessions_creation
from onolys_api.sessions import docs as sessions_docs
from onolys_api.usage import docs as usage_docs
from onolys_api.usage import limits as caps
from onolys_api.voice import docs as interview_docs
from onolys_api.voice.docs import InterviewDoc

pytestmark = pytest.mark.unit
SCENARIO = "sample-drinking-ambivalent"
GOAL = "Cut back to drinking only on weekends"


@pytest.fixture
def repo(blobs, *, db_factory):
    return db_factory(blobs)


def make_app(settings, repo, blobs, tools=None):
    return create_app(settings, db=repo, blobs=blobs, audio_tools=tools or StubTools())


@pytest.fixture
async def api(settings, repo, blobs):
    app = make_app(settings, repo, blobs)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    ) as c:
        yield c


def interview(repo, iid="iv1", uid="alice", state="ended", **kw):
    interview_docs.create_interview(repo,
        uid,
        iid,
        InterviewDoc(
            uid=uid, scenario_id=SCENARIO, voice="Kore", state=state,
            reservation_month="2026-11", **kw,
        ),
    )  # fmt: skip
    return iid


async def link(api, iid, headers=None, **extra):
    headers = headers if headers is not None else alice_headers()
    return await api.post("/v1/sessions", headers=headers, json={"interview_id": iid, **extra})


async def test_links_ended_interview_and_prefills_everything(api, repo):
    iid = interview(repo)
    r = await link(api, iid)
    assert r.status_code == 202
    sid = r.json()["session"]["id"]
    s = sessions_docs.get_session(repo, "alice", sid)
    assert (s.interview_id, s.language, s.title) == (
        iid,
        "en-US",
        "Evening drinking, unsure it's a problem",
    )
    assert interview_docs.get_interview(repo, "alice", iid).session_id == sid
    assert interview_docs.get_interview(repo, "alice", iid).state == "ended"  # `uploaded` only on audio/complete
    detail = (await api.get(f"/v1/sessions/{sid}", headers=alice_headers())).json()
    assert detail["interview_id"] == iid
    # the draft is returned by GET rating, with no final
    g = (await api.get(f"/v1/sessions/{sid}/rating", headers=alice_headers())).json()
    assert g["final"] is None and g["draft"]["card"] == {"change_goal": GOAL}


async def test_refunded_interview_cannot_be_linked(api, repo):
    iid = interview(repo, refunded=True)
    r = await link(api, iid)
    assert r.status_code == 409 and r.json()["details"][0]["code"] == "invalid_state"
    assert interview_docs.get_interview(repo, "alice", iid).session_id is None


async def test_list_tags_interview_sessions(api, repo):
    iid = interview(repo)
    sid = (await link(api, iid)).json()["session"]["id"]
    plain = (await api.post("/v1/sessions", headers=alice_headers(), json={})).json()["session"]["id"]
    items = {i["id"]: i for i in (await api.get("/v1/sessions", headers=alice_headers())).json()["items"]}
    assert items[sid]["interview_id"] == iid and items[plain]["interview_id"] is None


async def test_explicit_title_wins_over_default(api, repo):
    iid = interview(repo)
    sid = (await link(api, iid, title="My own")).json()["session"]["id"]
    assert sessions_docs.get_session(repo, "alice", sid).title == "My own"


async def test_no_rating_run_still_allowed(api, repo):
    iid = interview(repo)
    sid = (await link(api, iid)).json()["session"]["id"]
    r = await api.put(
        f"/v1/sessions/{sid}/rating",
        headers=alice_headers(),
        json={"final": True, "no_rating": True, "card": {"change_goal": GOAL}},
    )
    assert r.status_code == 202 and r.json()["no_rating"] is True
    assert sessions_docs.get_session(repo, "alice", sid).has_rating is False


@pytest.mark.parametrize("state", ["created", "live", "abandoned", "uploaded"])
async def test_non_ended_interview_is_409_invalid_state(api, repo, state):
    iid = interview(repo, state=state)
    r = await link(api, iid)
    assert r.status_code == 409 and r.json()["details"][0]["code"] == "invalid_state"
    assert interview_docs.get_interview(repo, "alice", iid).session_id is None
    assert sessions_docs.list_sessions(repo, "alice").items == []


async def test_foreign_or_unknown_interview_is_404_and_untouched(api, repo):
    iid = interview(repo, uid="bob")
    for target in (iid, "nope"):
        r = await link(api, target)
        assert r.status_code == 404 and r.json()["details"][0]["code"] == "not_found"
    assert interview_docs.get_interview(repo, "bob", iid).session_id is None


async def test_link_retry_returns_same_session_without_creating_a_duplicate(api, repo):
    iid = interview(repo)
    first = await link(api, iid)
    assert first.status_code == 202
    second = await link(api, iid)
    assert second.status_code == 202 and second.json() == first.json()
    assert interview_docs.get_interview(repo, "alice", iid).session_id == first.json()["session"]["id"]
    assert len(sessions_docs.list_sessions(repo, "alice").items) == 1


async def test_link_retry_after_upload_stage_is_409_conflict(api, repo):
    iid = interview(repo)
    sid = (await link(api, iid)).json()["session"]["id"]
    sessions_docs.update_session(repo, "alice", sid, {"state": "validating"}, status={"state": "validating"})
    response = await link(api, iid)
    assert response.status_code == 409 and response.json()["details"][0]["code"] == "conflict"
    assert interview_docs.get_interview(repo, "alice", iid).session_id == sid
    assert len(sessions_docs.list_sessions(repo, "alice").items) == 1


async def test_same_idempotency_key_for_different_interview_is_409_conflict(api, repo):
    first_iid = interview(repo, iid="first")
    second_iid = interview(repo, iid="second")
    headers = {**alice_headers(), "Idempotency-Key": "same-key"}
    first = await link(api, first_iid, headers=headers)
    response = await link(api, second_iid, headers=headers)
    assert first.status_code == 202
    assert response.status_code == 409 and response.json()["details"][0]["code"] == "conflict"
    assert interview_docs.get_interview(repo, "alice", second_iid).session_id is None
    assert len(sessions_docs.list_sessions(repo, "alice").items) == 1


async def test_link_is_atomic_under_a_race(repo):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from onolys_api.rating.docs import RatingDraftDoc
    from onolys_api.sessions.models import SessionDoc, SessionStatusDoc

    iid = interview(repo)
    barrier = threading.Barrier(2)

    def go(n):
        barrier.wait(timeout=30)
        return sessions_creation.create_session_for_interview(repo,
            "alice", iid, f"s{n}", SessionDoc(uid="alice", interview_id=iid),
            SessionStatusDoc(uid="alice"), RatingDraftDoc(card={}),
        )  # fmt: skip

    with ThreadPoolExecutor(2) as ex:
        out = list(ex.map(go, range(2)))
    assert sorted(out) == ["already_linked", "linked"]
    (session,) = sessions_docs.list_sessions(repo, "alice").items
    assert interview_docs.get_interview(repo, "alice", iid).session_id == session.id


async def test_idempotent_replay_returns_same_session(api, repo):
    iid = interview(repo)
    h = {**alice_headers(), "Idempotency-Key": "k1"}
    a = await link(api, iid, headers=h)
    b = await link(api, iid, headers=h)
    assert b.headers["Idempotent-Replayed"] == "true" and a.json() == b.json()


async def test_plain_session_has_no_interview_and_no_draft(api, repo):
    sid = (await api.post("/v1/sessions", headers=alice_headers(), json={})).json()["session"]["id"]
    assert sessions_docs.get_session(repo, "alice", sid).interview_id is None
    assert (await api.get(f"/v1/sessions/{sid}/rating", headers=alice_headers())).json()["draft"] is None


# ---- validate rules ----


async def upload(settings, repo, blobs, seconds, iid=None):
    tools = StubTools(probe=ProbeResult(duration_s=seconds, audio_streams=1))
    app = make_app(settings, repo, blobs, tools)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    ) as c:
        body = {"interview_id": iid} if iid else {}
        sid = (await c.post("/v1/sessions", json=body, headers=alice_headers())).json()["session"]["id"]
        data = MAGIC["wav"]
        up = (
            await c.post(
                f"/v1/sessions/{sid}/audio",
                json={"content_type": "audio/wav", "size_bytes": len(data)},
                headers=alice_headers(),
            )
        ).json()
        blobs.put_bytes(f"uploads/alice/{sid}/{up['upload_id']}", data)
        assert (await c.post(f"/v1/sessions/{sid}/audio/complete", headers=alice_headers())).status_code == 202
    app.state.runner.handlers.pop("transcribe")
    app.state.queue.drain()
    return sid


async def test_640s_interview_fails_interview_too_long(settings, repo, blobs):
    iid = interview(repo)
    sid = await upload(settings, repo, blobs, 640.0, iid)
    with pytest.raises(NotFoundError):  # an upload failure leaves no session
        sessions_docs.get_session(repo, "alice", sid)
    assert sessions_docs.get_status(repo, "alice", sid).error_code == "interview_too_long"
    assert blobs.list_keys(f"alice/{sid}/") == []


async def test_630s_interview_passes_the_tolerance_edge(settings, repo, blobs):
    sid = await upload(settings, repo, blobs, 630.0, interview(repo))
    s = sessions_docs.get_session(repo, "alice", sid)
    assert s.state == "transcribing" and s.warnings == []


async def test_640s_plain_upload_is_unchanged(settings, repo, blobs):
    sid = await upload(settings, repo, blobs, 640.0)
    s = sessions_docs.get_session(repo, "alice", sid)
    assert s.state == "transcribing" and s.warnings == []


async def test_250s_interview_warns_short_interview_not_short_recording(settings, repo, blobs):
    sid = await upload(settings, repo, blobs, 250.0, interview(repo))
    s = sessions_docs.get_session(repo, "alice", sid)
    assert s.state == "transcribing" and s.warnings == ["short_interview"]


async def test_400s_interview_has_no_warning(settings, repo, blobs):
    sid = await upload(settings, repo, blobs, 400.0, interview(repo))
    assert sessions_docs.get_session(repo, "alice", sid).warnings == []  # above AI_MIN, no short_recording


async def test_250s_plain_upload_still_short_recording(settings, repo, blobs):
    sid = await upload(settings, repo, blobs, 250.0)
    assert sessions_docs.get_session(repo, "alice", sid).warnings == ["short_recording"]


async def test_audio_complete_marks_interview_uploaded(settings, repo, blobs):
    iid = interview(repo)
    await upload(settings, repo, blobs, 400.0, iid)
    assert interview_docs.get_interview(repo, "alice", iid).state == "uploaded"


async def test_failed_validation_unlinks_the_interview_so_the_unit_can_relink(
    settings, repo, blobs
):
    iid = interview(repo)
    await upload(settings, repo, blobs, 640.0, iid)
    iv = interview_docs.get_interview(repo, "alice", iid)  # back to `ended`, unlinked (not lost)
    assert (iv.state, iv.session_id) == ("ended", None)


# ---- a relay/upload mismatch beyond max(60 s, 15 %) is OUR error ----


@pytest.mark.parametrize(
    ("relay_s", "upload_s"),
    [(300.0, 310.0), (300.0, 331.0), (600.0, 689.0), (180.0, 240.0), (None, 310.0)],
)
async def test_linked_upload_within_the_threshold_proceeds(settings, repo, blobs, relay_s, upload_s):
    # a long relay is capped at AI_MAX_SECONDS (600): raise the ceiling so only the match rule decides
    settings = settings.model_copy(update={'ai_max_seconds': 700})
    iid = interview(repo, duration_s=relay_s)
    sid = await upload(settings, repo, blobs, upload_s, iid)
    s = sessions_docs.get_session(repo, "alice", sid)
    assert s.state == "transcribing"


@pytest.mark.parametrize(("relay_s", "upload_s"), [(600.0, 691.0), (180.0, 241.0), (120.0, 600.0)])
async def test_linked_upload_beyond_the_threshold_stops_as_our_error(
    settings, repo, blobs, relay_s, upload_s
):
    settings = settings.model_copy(update={'ai_max_seconds': 700})
    iid = interview(repo, duration_s=relay_s)
    sid = await upload(settings, repo, blobs, upload_s, iid)
    s, st = sessions_docs.get_session(repo, "alice", sid), sessions_docs.get_status(repo, "alice", sid)
    assert s.state == "failed" and s.warnings == []
    assert (s.error.code, s.error.kind, s.error.counted) == ("internal_error", "permanent_internal", False)
    assert (st.error_code, st.error_kind, st.counted, st.retries_left) == (
        "internal_error", "permanent_internal", False, 0,
    )  # fmt: skip
    assert blobs.list_keys(f"alice/{sid}/audio/")  # data kept (the audio passed validation)
    assert usage_docs.get_usage_month(repo, "alice", caps.utc_month()).runs == 0
    assert (usage_docs.get_user(repo, "alice") is None) or usage_docs.get_user(repo, "alice").active_runs == 0
