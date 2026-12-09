"""Rating card: drafts, final revisions, limits, states, no GCS objects.

Runs against the isolated local Firestore emulator.
"""

import uuid

import httpx
import pytest
from helpers.auth import emulator_token
from helpers.firestore import session_paths

from onolys_api.app import create_app
from onolys_api.external.cloud_tasks.queue import InProcessQueue
from onolys_api.external.gcs.local import LocalBlobStore
from onolys_api.rating import cards
from onolys_api.rating import docs as rating_docs
from onolys_api.reports import docs as report_docs
from onolys_api.runs import docs as run_docs
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions import lifecycle
from onolys_api.tasks.handlers import task_name
from onolys_api.utils.config import Settings

pytestmark = pytest.mark.unit


# All data access uses the isolated Firestore emulator.
@pytest.fixture
def repo(tmp_path, *, db_factory):
    blobs = LocalBlobStore(tmp_path / "blobs", bucket="test-bucket")
    return db_factory(blobs)


@pytest.fixture
def hook_calls(monkeypatch):
    calls = []
    monkeypatch.setattr(cards, "maybe_start_first_run", lambda *a: calls.append(a))
    return calls


@pytest.fixture
async def env(repo, hook_calls):
    uid = f"u{uuid.uuid4().hex[:10]}"
    h = {"Authorization": "Bearer " + emulator_token(uid)}
    app = create_app(Settings(env="test"), db=repo, blobs=repo.blobs)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        sid = (await c.post("/v1/sessions", json={}, headers=h)).json()["session"]["id"]
        yield c, h, repo, uid, sid


def card(**kw):
    base = {
        "change_goal": "cut back on drinking",
        "globals": {"cct": {"score": 4, "reason": "good"}},
        "counts": {"gi": {"count": 2, "note": "n"}},
        "notes": "extra",
    }
    return {**base, **kw}


async def put(c, h, sid, body):
    return await c.put(f"/v1/sessions/{sid}/rating", json=body, headers=h)


async def test_draft_stored_never_submits_or_starts_run(env, hook_calls):
    c, h, repo, uid, sid = env
    r = await put(c, h, sid, {"final": False, "card": {"notes": "wip", "change_goal": ""}})
    assert r.status_code == 202
    s = sessions_docs.get_session(repo, uid, sid)
    assert (s.rating_submitted, s.has_rating, s.change_goal, s.first_run_id) == (
        False, False, None, None,
    )  # fmt: skip
    assert rating_docs.latest_rating(repo, uid, sid) is None and run_docs.list_runs(repo, uid, sid) == []
    assert sessions_docs.get_status(repo, uid, sid).rating_submitted is False
    assert hook_calls == []
    g = (await c.get(f"/v1/sessions/{sid}/rating", headers=h)).json()
    assert g["draft"]["card"]["notes"] == "wip" and g["final"] is None


async def test_draft_overwritten_single_doc(env):
    c, h, repo, uid, sid = env
    await put(c, h, sid, {"final": False, "card": {"notes": "one"}})
    await put(c, h, sid, {"final": False, "card": {"notes": "two"}})
    g = (await c.get(f"/v1/sessions/{sid}/rating", headers=h)).json()
    assert g["draft"]["card"] == {"notes": "two"}


async def test_draft_checks_shape_and_limits_only(env):
    c, h, repo, uid, sid = env
    # incomplete values are accepted in a draft (the engine checks shape and limits only)
    r = await put(c, h, sid, {"final": False, "card": {"globals": {"cct": {"score": None}}}})
    assert r.status_code == 202
    for bad in (
        {"notes": "x" * 3001},
        {"globals": {"cct": {"reason": "x" * 1001}}},
        {"globals": {"cct": {"example": {"text": "x" * 1001}}}},
        {"counts": {"gi": {"note": "x" * 1001}}},
    ):
        r = await put(c, h, sid, {"final": False, "card": bad})
        assert r.status_code == 422 and r.json()["details"][0]["code"] == "rating_invalid", bad


@pytest.mark.parametrize(
    ("bad", "path", "code"),
    [
        ({"globals": {"nope": {"score": 3}}}, "globals/nope", "unknown_key"),
        ({"counts": {"cct": {"count": 1}}}, "counts/cct", "unknown_key"),
        ({"globals": {"cct": {"score": 9}}}, "globals/cct/score", "out_of_range"),
        ({"counts": {"gi": {"count": -1}}}, "counts/gi/count", "out_of_range"),
        ({"coded_span": {"from_s": 0, "to_s": 5}}, "coded_span", "unknown_key"),
        ({"globals": {"cct": {"score": "x"}}}, "globals/cct/score", "invalid_type"),
    ],
)
@pytest.mark.parametrize("final", [False, True])
async def test_invalid_card_returns_issue_code_without_field(env, bad, path, code, final):
    c, h, repo, uid, sid = env
    r = await put(c, h, sid, {"final": final, "card": card(**bad)})
    assert r.status_code == 422, r.text
    details = r.json()["details"]
    assert details == [
        {"code": "rating_invalid", "message": "The rating card is not valid.", "issue": code},
    ]
    assert rating_docs.latest_rating(repo, uid, sid) is None
    assert rating_docs.get_rating_draft(repo, uid, sid) is None


async def test_unknown_card_key_is_not_logged(env, caplog):
    c, h, repo, uid, sid = env
    with caplog.at_level("WARNING"):
        r = await put(c, h, sid, {"final": False, "card": card(globals={"USER-TYPED-KEY": {}})})
    assert r.status_code == 422
    (record,) = [x for x in caplog.records if x.getMessage() == "api_error"]
    assert record.fields["detail"] == "invalid rating card: 1 unknown_key"
    assert "USER-TYPED-KEY" not in str(record.fields)


async def test_draft_with_unset_change_goal_still_autosaves(env):
    c, h, repo, uid, sid = env
    for goal in (None, "", "  "):
        r = await put(c, h, sid, {"final": False, "card": card(change_goal=goal)})
        assert r.status_code == 202, (goal, r.text)
    r = await put(c, h, sid, {"final": False, "card": {"globals": {"cct": {"score": 3}}}})
    assert r.status_code == 202
    assert (
        await put(c, h, sid, {"final": True, "card": card(change_goal=None)})
    ).status_code == 422


async def test_draft_size_cap(env):
    c, h, repo, uid, sid = env
    r = await put(c, h, sid, {"final": False, "card": {"junk": "x" * 300_000}})
    assert r.status_code == 422 and r.json()["details"][0]["code"] == "rating_invalid"


async def test_limits_at_boundary_ok(env):
    c, h, *_, sid = env
    full = card(
        notes="n" * 3000,
        globals={"cct": {"score": 5, "reason": "r" * 1000, "example": {"at_s": 3, "text": "e" * 1000}}},
        counts={"gi": {"count": 0, "note": "z" * 1000}},
    )  # fmt: skip
    assert (await put(c, h, sid, {"final": True, "card": full})).status_code == 202


@pytest.mark.parametrize(
    "bad",
    [
        {"notes": "x" * 3001},
        {"globals": {"cct": {"score": 4, "reason": "x" * 1001}}},
        {"globals": {"cct": {"score": 4, "example": {"at_s": 1, "text": "x" * 1001}}}},
        {"counts": {"gi": {"count": 1, "note": "x" * 1001}}},
        {"globals": {"cct": {"score": 6}}},
        {"globals": {"nope": {"score": 3}}},
        {"counts": {"gi": {"count": -1}}},
        {"change_goal": "  "},
    ],
)
async def test_final_invalid_422_nothing_written(env, bad, hook_calls):
    c, h, repo, uid, sid = env
    r = await put(c, h, sid, {"final": True, "card": card(**bad)})
    assert r.status_code == 422
    body = r.json()
    assert body["details"][0]["code"] == "rating_invalid"
    assert "x" * 50 not in r.text
    assert rating_docs.latest_rating(repo, uid, sid) is None
    assert sessions_docs.get_session(repo, uid, sid).rating_submitted is False and hook_calls == []


async def test_final_requires_change_goal(env):
    c, h, *_, sid = env
    c0 = card()
    del c0["change_goal"]
    r = await put(c, h, sid, {"final": True, "card": c0})
    assert r.status_code == 422 and r.json()["details"][0]["code"] == "rating_invalid"


async def test_final_rating_preserves_the_session_span(env):
    c, h, repo, uid, sid = env
    span = {"start_turn": 0, "end_turn": 1}
    sessions_docs.update_session(repo, uid, sid, {"coded_span": span})
    assert (await put(c, h, sid, {"final": True, "card": card()})).status_code == 202
    assert sessions_docs.get_session(repo, uid, sid).coded_span.model_dump(exclude_none=True) == span


async def test_final_creates_revision_and_updates_session(env, hook_calls):
    c, h, repo, uid, sid = env
    r = await put(c, h, sid, {"final": True, "card": card()})
    assert r.status_code == 202
    rid = r.json()["rating_id"]
    doc, _ = cards.read_rating(repo, uid, sid)
    assert doc.id == rid
    assert doc.card["change_goal"] == "cut back on drinking" and doc.no_rating is False
    s = sessions_docs.get_session(repo, uid, sid)
    assert s.rating_submitted and s.has_rating
    assert s.change_goal == "cut back on drinking" and s.coded_span is None
    st = sessions_docs.get_status(repo, uid, sid)
    assert st.rating_submitted and st.has_rating
    assert len(hook_calls) == 1 and hook_calls[0][2:4] == (uid, sid)


async def test_a_submitted_rating_is_final_a_second_final_is_refused(env):
    c, h, repo, uid, sid = env  # once submitted it is final
    r1 = (await put(c, h, sid, {"final": True, "card": card(change_goal="one")})).json()
    r = await put(c, h, sid, {"final": True, "card": card(change_goal="two")})
    assert r.status_code == 409 and r.json()["details"][0]["code"] == "rating_final"
    assert rating_docs.latest_rating(repo, uid, sid).id == r1["rating_id"]
    assert sessions_docs.get_session(repo, uid, sid).change_goal == "one"
    g = (await c.get(f"/v1/sessions/{sid}/rating", headers=h)).json()
    assert g["final"]["rating_id"] == r1["rating_id"] and g["final"]["card"]["change_goal"] == "one"
    r = await put(c, h, sid, {"final": False, "card": {"notes": "still ok"}})  # drafts stay open
    assert r.status_code == 202


@pytest.mark.parametrize("state", ["running", "failed"])
async def test_first_run_locks_final_rating_but_drafts_stay_open(env, state, hook_calls):
    c, h, repo, uid, sid = env
    sessions_docs.update_session(repo,
        uid, sid, {"state": state, "first_run_id": "run-first", "change_goal": "original"},
        status={"state": state},
    )
    # Reject before validating the card, as well as for a valid new goal.
    for goal in ("replacement", ""):
        r = await put(c, h, sid, {"final": True, "card": card(change_goal=goal)})
        assert r.status_code == 409 and r.json()["details"][0]["code"] == "rating_final", r.text
    assert rating_docs.latest_rating(repo, uid, sid) is None
    session = sessions_docs.get_session(repo, uid, sid)
    assert session.change_goal == "original" and session.rating_submitted is False
    assert sessions_docs.get_status(repo, uid, sid).rating_submitted is False
    assert hook_calls == []
    draft = card(change_goal="draft goal")
    assert (await put(c, h, sid, {"final": False, "card": draft})).status_code == 202
    assert rating_docs.get_rating_draft(repo, uid, sid).card == draft
    assert sessions_docs.get_session(repo, uid, sid).change_goal == "original"


async def test_get_empty(env):
    c, h, *_, sid = env
    g = await c.get(f"/v1/sessions/{sid}/rating", headers=h)
    assert g.status_code == 200 and g.json().get("final") is None and g.json().get("draft") is None


async def test_get_draft_only_when_newer_than_final(env):
    c, h, repo, uid, sid = env
    await put(c, h, sid, {"final": False, "card": {"notes": "old draft"}})
    await put(c, h, sid, {"final": True, "card": card()})
    g = (await c.get(f"/v1/sessions/{sid}/rating", headers=h)).json()
    assert g["final"] is not None and g.get("draft") is None  # final is newer
    await put(c, h, sid, {"final": False, "card": {"notes": "newer draft"}})
    g = (await c.get(f"/v1/sessions/{sid}/rating", headers=h)).json()
    assert g["final"] is not None and g["draft"]["card"]["notes"] == "newer draft"
    assert g["draft"]["updated_at"]


async def test_draft_after_final_does_not_change_flags(env):
    c, h, repo, uid, sid = env
    await put(c, h, sid, {"final": True, "card": card()})
    await put(c, h, sid, {"final": False, "card": {"notes": "later"}})
    s = sessions_docs.get_session(repo, uid, sid)
    assert s.rating_submitted and s.has_rating and s.change_goal == "cut back on drinking"


async def test_no_rating_flag(env):
    c, h, repo, uid, sid = env
    r = await put(c, h, sid, {"final": True, "no_rating": True, "card": {"change_goal": "g"}})
    assert r.status_code == 202
    doc, _ = cards.read_rating(repo, uid, sid)
    assert doc.id == r.json()["rating_id"]
    assert doc.no_rating is True and doc.has_rating is False
    s = sessions_docs.get_session(repo, uid, sid)
    assert s.rating_submitted is True and s.has_rating is False and s.change_goal == "g"
    st = sessions_docs.get_status(repo, uid, sid)
    assert st.rating_submitted is True and st.has_rating is False
    g = (await c.get(f"/v1/sessions/{sid}/rating", headers=h)).json()
    assert g["final"]["no_rating"] is True


async def test_empty_final_card_detected_as_no_rating(env):
    c, h, repo, uid, sid = env
    empty = {
        "change_goal": "g",
        "globals": {"cct": {"score": None, "reason": ""}},
        "counts": {"gi": {"count": None}},
        "notes": "  ",
    }
    r = await put(c, h, sid, {"final": True, "card": empty})
    assert r.status_code == 202
    doc, _ = cards.read_rating(repo, uid, sid)
    assert doc.id == r.json()["rating_id"] and doc.no_rating is True
    s = sessions_docs.get_session(repo, uid, sid)
    assert s.rating_submitted is True and s.has_rating is False
    # a submitted rating is final, even a "no rating" one
    assert (await put(c, h, sid, {"final": True, "card": card()})).status_code == 409
    assert sessions_docs.get_session(repo, uid, sid).has_rating is False


async def test_notes_alone_count_as_rating(env):
    c, h, repo, uid, sid = env
    await put(c, h, sid, {"final": True, "card": {"change_goal": "g", "notes": "some"}})
    assert sessions_docs.get_session(repo, uid, sid).has_rating is True


@pytest.mark.parametrize(
    "state", ["created", "uploading", "validating", "transcribing", "awaiting_input", "running",
              "failed"],
)  # fmt: skip
async def test_allowed_in_every_state_but_deleting(env, state):
    c, h, repo, uid, sid = env
    sessions_docs.update_session(repo, uid, sid, {"state": state}, status={"state": state})
    for final in (False, True):
        body = {"final": final, "card": card()}
        assert (await put(c, h, sid, body)).status_code == 202
    assert (await c.get(f"/v1/sessions/{sid}/rating", headers=h)).status_code == 200
    assert sessions_docs.get_session(repo, uid, sid).state == state  # the PUT never moves the state


async def test_final_rating_is_refused_once_the_report_is_ready(env):
    """A successful report makes the rating final; drafts are still just drafts."""
    c, h, repo, uid, sid = env
    first = await put(c, h, sid, {"final": True, "card": card()})
    assert first.status_code == 202
    sessions_docs.update_session(repo, uid, sid, {"state": "report_ready"}, status={"state": "report_ready"})
    r = await put(c, h, sid, {"final": True, "card": card(notes="edited")})
    assert r.status_code == 409 and r.json()["details"][0]["code"] == "rating_final", r.text
    assert rating_docs.latest_rating(repo, uid, sid).id == first.json()["rating_id"]  # nothing new written
    assert (await put(c, h, sid, {"final": False, "card": card()})).status_code == 202


async def test_rejected_in_deleting(env):
    c, h, repo, uid, sid = env
    sessions_docs.update_session(repo, uid, sid, {"state": "deleting"}, status={"state": "deleting"})
    for final in (False, True):
        r = await put(c, h, sid, {"final": final, "card": card()})
        assert r.status_code == 404
    assert (await c.get(f"/v1/sessions/{sid}/rating", headers=h)).status_code == 404
    assert rating_docs.latest_rating(repo, uid, sid) is None and rating_docs.get_rating_draft(repo, uid, sid) is None


async def test_other_user_gets_404(env):
    c, h, repo, uid, sid = env
    other = {"Authorization": "Bearer " + emulator_token('mallory')}
    assert (await put(c, other, sid, {"final": True, "card": card()})).status_code == 404
    assert (await c.get(f"/v1/sessions/{sid}/rating", headers=other)).status_code == 404
    assert (await c.get(f"/v1/sessions/{sid}/rating")).status_code == 401


async def test_no_object_written_to_blob_store(env):
    c, h, repo, uid, sid = env
    await put(c, h, sid, {"final": False, "card": {"notes": "d"}})
    await put(c, h, sid, {"final": True, "card": card()})
    await c.get(f"/v1/sessions/{sid}/rating", headers=h)
    assert repo.blobs.list_keys("") == []


async def test_openapi_has_rating_and_no_upload_or_parse(firestore_client):
    app = create_app(Settings(env="test"))
    spec = app.openapi()
    p = spec["paths"]["/v1/sessions/{id}/rating"]
    assert set(p) == {"put", "get"} and p["put"]["operationId"] == "putRating"
    assert "202" in p["put"]["responses"]
    # No audio-upload or parse routes; the only allowed "upload" path is the read-only limits
    # endpoint (GET /v1/upload-limits).
    for path, ops in spec["paths"].items():
        low = path.lower()
        assert "parse" not in low, path
        if path == "/v1/upload-limits":
            assert set(ops) == {"get"}, ops
        else:
            assert "upload" not in low, path
    assert not any("rating" in path and "audio" in path for path in spec["paths"])


async def test_two_racing_final_ratings_the_second_conflicts_and_adds_no_revision(monkeypatch, env):
    """A competing submit commits between the route's check and its write."""
    c, h, repo, uid, sid = env
    transition = lifecycle.transition_session
    winner = None

    def submit_before_transition(*args, **kwargs):
        nonlocal winner
        monkeypatch.setattr(lifecycle, "transition_session", transition)
        winner = cards.save_rating(
            repo, InProcessQueue(task_name_fn=task_name), Settings(env="test"), uid, sid, card(change_goal="winner"), final=True
        )
        return transition(*args, **kwargs)

    monkeypatch.setattr(lifecycle, "transition_session", submit_before_transition)
    r = await c.put(f"/v1/sessions/{sid}/rating", json={"final": True, "card": card()}, headers=h)
    assert r.status_code == 409 and r.json()["details"][0]["code"] == "rating_final", r.text
    final, draft = cards.read_rating(repo, uid, sid)
    assert final.id == winner["rating_id"] and final.card["change_goal"] == "winner"
    assert draft is None
    assert [p for p in session_paths(repo, sid) if p.startswith(f"sessions/{sid}/ratings/")] == [
        f"sessions/{sid}/ratings/{final.id}"
    ]


async def test_first_run_started_after_route_read_blocks_final_in_transaction(monkeypatch, env, hook_calls):
    """The run commits after the early session read, before the rating transaction."""
    c, h, repo, uid, sid = env
    sessions_docs.update_session(repo, uid, sid, {"change_goal": "original"})
    orig_list = report_docs.list_reports
    fired = []

    def list_then_start(db, u, s):
        reports = orig_list(db, u, s)
        if not fired:
            fired.append(1)
            sessions_docs.update_session(repo,
                u, s, {"state": "running", "first_run_id": "run-first"},
                status={"state": "running"},
            )
        return reports

    monkeypatch.setattr(report_docs, "list_reports", list_then_start)
    r = await put(c, h, sid, {"final": True, "card": card(change_goal="replacement")})
    assert fired == [1]
    assert r.status_code == 409 and r.json()["details"][0]["code"] == "rating_final", r.text
    session = sessions_docs.get_session(repo, uid, sid)
    assert session.first_run_id == "run-first" and session.change_goal == "original"
    assert session.rating_submitted is False and session.has_rating is False
    assert sessions_docs.get_status(repo, uid, sid).rating_submitted is False
    assert rating_docs.latest_rating(repo, uid, sid) is None and hook_calls == []
