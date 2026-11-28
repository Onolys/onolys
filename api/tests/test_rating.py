"""Rating card: drafts, final revisions, limits, states, no GCS objects.

Runs on FakeRepo always and on the Firestore emulator when FIRESTORE_EMULATOR_HOST is set.
"""

import json
import os
import uuid
from pathlib import Path

import httpx
import pytest
from cards import valid_card

from onolys_api import rating as rating_mod
from onolys_api.app import create_app
from onolys_api.config import Settings
from onolys_api.rating import validate_rating
from onolys_api.rating.rating import is_no_rating
from onolys_api.rating.rating import validate_rating as engine_validate
from onolys_api.repo.fake import FakeRepo
from onolys_api.repo.models import RatingDoc, utcnow
from onolys_api.routes import rating as rating_routes

pytestmark = pytest.mark.unit
HAS_EMULATOR = bool(os.environ.get("FIRESTORE_EMULATOR_HOST"))


# [firestore] twins run only for tests marked @pytest.mark.firestore_smoke (see conftest.py);
# the rest of this file is HTTP/validation logic, covered on FakeRepo.
@pytest.fixture(params=["fake", "firestore"])
def repo(request, tmp_path):
    from onolys_api.storage.fake import FakeBlobStore

    blobs = FakeBlobStore(tmp_path / "blobs", bucket="test-bucket")
    if request.param == "fake":
        return FakeRepo(blobs)
    if not HAS_EMULATOR:
        pytest.skip("FIRESTORE_EMULATOR_HOST not set")
    from google.auth.credentials import AnonymousCredentials
    from google.cloud import firestore

    from onolys_api.repo.firestore import FirestoreRepo

    return FirestoreRepo(
        firestore.Client(project="demo-onolys", credentials=AnonymousCredentials()), blobs
    )


@pytest.fixture
def hook_calls(monkeypatch):
    calls = []
    monkeypatch.setattr(rating_routes, "maybe_start_first_run", lambda *a: calls.append(a))
    return calls


@pytest.fixture
async def env(repo, hook_calls):
    uid = f"u{uuid.uuid4().hex[:10]}"
    h = {"Authorization": f"Bearer test:{uid}"}
    app = create_app(Settings(env="test", auth_mode="fake"), repo=repo, blobs=repo._blobs)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        sid = (await c.post("/v1/sessions", json={}, headers=h)).json()["session"]["id"]
        yield c, h, repo, uid, sid


def card(**kw):
    base = {
        "change_goal": "cut back on drinking",
        "coded_span": {"from_s": 0, "to_s": 600},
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
    s = repo.get_session(uid, sid)
    assert (s.rating_submitted, s.has_rating, s.change_goal, s.first_run_id) == (
        False, False, None, None,
    )  # fmt: skip
    assert repo.latest_rating(uid, sid) is None and repo.list_runs(uid, sid) == []
    assert repo.get_status(uid, sid).rating_submitted is False
    assert hook_calls == []
    g = (await c.get(f"/v1/sessions/{sid}/rating", headers=h)).json()
    assert g["draft"]["card"]["notes"] == "wip" and g["final"] is None


@pytest.mark.firestore_smoke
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
        ({"coded_span": {"from_s": -1, "to_s": 5}}, "coded_span/from_s", "out_of_range"),
        ({"globals": {"cct": {"score": "x"}}}, "globals/cct/score", "invalid_type"),
    ],
)
@pytest.mark.parametrize("final", [False, True])
async def test_engine_rules_reject_with_engine_issue_format(env, bad, path, code, final):
    """Cards the interim jsonschema-only validator accepted; the engine rejects them."""
    c, h, repo, uid, sid = env
    r = await put(c, h, sid, {"final": final, "card": card(**bad)})
    assert r.status_code == 422, r.text
    details = r.json()["details"]
    assert any(d["field"] == path and d["issue"] == code for d in details), details
    assert all(d["code"] == "rating_invalid" for d in details)
    assert repo.latest_rating(uid, sid) is None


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
        {"coded_span": {"from_s": 10, "to_s": 5}},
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
    assert repo.latest_rating(uid, sid) is None
    assert repo.get_session(uid, sid).rating_submitted is False and hook_calls == []


async def test_final_requires_change_goal(env):
    c, h, *_, sid = env
    c0 = card()
    del c0["change_goal"]
    r = await put(c, h, sid, {"final": True, "card": c0})
    assert r.status_code == 422 and r.json()["details"][0]["code"] == "rating_invalid"


@pytest.mark.firestore_smoke
async def test_final_without_coded_span_preserves_the_caller_span(env):
    c, h, repo, uid, sid = env
    span = {"start_turn": 0, "end_turn": 1}
    repo.update_session(uid, sid, {"coded_span": span})
    c2 = card()
    del c2["coded_span"]
    assert (await put(c, h, sid, {"final": True, "card": c2})).status_code == 202
    assert repo.get_session(uid, sid).coded_span.model_dump(exclude_none=True) == span


@pytest.mark.firestore_smoke
async def test_final_creates_revision_and_updates_session(env, hook_calls):
    c, h, repo, uid, sid = env
    r = await put(c, h, sid, {"final": True, "card": card()})
    assert r.status_code == 202
    rid = r.json()["rating_id"]
    doc = repo.get_rating(uid, sid, rid)
    assert doc.card["change_goal"] == "cut back on drinking" and doc.no_rating is False
    s = repo.get_session(uid, sid)
    assert s.rating_submitted and s.has_rating
    assert s.change_goal == "cut back on drinking" and s.coded_span is None
    st = repo.get_status(uid, sid)
    assert st.rating_submitted and st.has_rating
    assert len(hook_calls) == 1 and hook_calls[0][2:4] == (uid, sid)


@pytest.mark.firestore_smoke
async def test_a_submitted_rating_is_final_a_second_final_is_refused(env):
    c, h, repo, uid, sid = env  # once submitted it is final
    r1 = (await put(c, h, sid, {"final": True, "card": card(change_goal="one")})).json()
    r = await put(c, h, sid, {"final": True, "card": card(change_goal="two")})
    assert r.status_code == 409 and r.json()["details"][0]["code"] == "rating_final"
    assert repo.latest_rating(uid, sid).id == r1["rating_id"]
    assert repo.get_session(uid, sid).change_goal == "one"
    g = (await c.get(f"/v1/sessions/{sid}/rating", headers=h)).json()
    assert g["final"]["rating_id"] == r1["rating_id"] and g["final"]["card"]["change_goal"] == "one"
    r = await put(c, h, sid, {"final": False, "card": {"notes": "still ok"}})  # drafts stay open
    assert r.status_code == 202


@pytest.mark.firestore_smoke
@pytest.mark.parametrize("state", ["running", "failed"])
async def test_first_run_locks_final_rating_but_drafts_stay_open(env, state, hook_calls):
    c, h, repo, uid, sid = env
    repo.update_session(
        uid, sid, {"state": state, "first_run_id": "run-first", "change_goal": "original"},
        status={"state": state},
    )
    # Reject before validating the card, as well as for a valid new goal.
    for goal in ("replacement", ""):
        r = await put(c, h, sid, {"final": True, "card": card(change_goal=goal)})
        assert r.status_code == 409 and r.json()["details"][0]["code"] == "rating_final", r.text
    assert repo.latest_rating(uid, sid) is None
    session = repo.get_session(uid, sid)
    assert session.change_goal == "original" and session.rating_submitted is False
    assert repo.get_status(uid, sid).rating_submitted is False
    assert hook_calls == []
    draft = card(change_goal="draft goal")
    assert (await put(c, h, sid, {"final": False, "card": draft})).status_code == 202
    assert repo.get_rating_draft(uid, sid).card == draft
    assert repo.get_session(uid, sid).change_goal == "original"


async def test_get_empty(env):
    c, h, *_, sid = env
    g = await c.get(f"/v1/sessions/{sid}/rating", headers=h)
    assert g.status_code == 200 and g.json().get("final") is None and g.json().get("draft") is None


@pytest.mark.firestore_smoke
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
    s = repo.get_session(uid, sid)
    assert s.rating_submitted and s.has_rating and s.change_goal == "cut back on drinking"


async def test_no_rating_flag(env):
    c, h, repo, uid, sid = env
    r = await put(c, h, sid, {"final": True, "no_rating": True, "card": {"change_goal": "g"}})
    assert r.status_code == 202
    doc = repo.get_rating(uid, sid, r.json()["rating_id"])
    assert doc.no_rating is True and doc.has_rating is False
    s = repo.get_session(uid, sid)
    assert s.rating_submitted is True and s.has_rating is False and s.change_goal == "g"
    st = repo.get_status(uid, sid)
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
    assert repo.get_rating(uid, sid, r.json()["rating_id"]).no_rating is True
    s = repo.get_session(uid, sid)
    assert s.rating_submitted is True and s.has_rating is False
    # a submitted rating is final, even a "no rating" one
    assert (await put(c, h, sid, {"final": True, "card": card()})).status_code == 409
    assert repo.get_session(uid, sid).has_rating is False


async def test_notes_alone_count_as_rating(env):
    c, h, repo, uid, sid = env
    await put(c, h, sid, {"final": True, "card": {"change_goal": "g", "notes": "some"}})
    assert repo.get_session(uid, sid).has_rating is True


@pytest.mark.parametrize(
    "state", ["created", "uploading", "validating", "transcribing", "awaiting_input", "running",
              "failed"],
)  # fmt: skip
async def test_allowed_in_every_state_but_deleting(env, state):
    c, h, repo, uid, sid = env
    repo.update_session(uid, sid, {"state": state}, status={"state": state})
    for final in (False, True):
        body = {"final": final, "card": card()}
        assert (await put(c, h, sid, body)).status_code == 202
    assert (await c.get(f"/v1/sessions/{sid}/rating", headers=h)).status_code == 200
    assert repo.get_session(uid, sid).state == state  # the PUT never moves the state


async def test_final_rating_is_refused_once_the_report_is_ready(env):
    """A successful report makes the rating final; drafts are still just drafts."""
    c, h, repo, uid, sid = env
    first = await put(c, h, sid, {"final": True, "card": card()})
    assert first.status_code == 202
    repo.update_session(uid, sid, {"state": "report_ready"}, status={"state": "report_ready"})
    r = await put(c, h, sid, {"final": True, "card": card(notes="edited")})
    assert r.status_code == 409 and r.json()["details"][0]["code"] == "rating_final", r.text
    assert repo.latest_rating(uid, sid).id == first.json()["rating_id"]  # nothing new written
    assert (await put(c, h, sid, {"final": False, "card": card()})).status_code == 202


async def test_rejected_in_deleting(env):
    c, h, repo, uid, sid = env
    repo.update_session(uid, sid, {"state": "deleting"}, status={"state": "deleting"})
    for final in (False, True):
        r = await put(c, h, sid, {"final": final, "card": card()})
        assert r.status_code == 404
    assert (await c.get(f"/v1/sessions/{sid}/rating", headers=h)).status_code == 404
    assert repo.latest_rating(uid, sid) is None and repo.get_rating_draft(uid, sid) is None


@pytest.mark.firestore_smoke
async def test_other_user_gets_404(env):
    c, h, repo, uid, sid = env
    other = {"Authorization": "Bearer test:mallory"}
    assert (await put(c, other, sid, {"final": True, "card": card()})).status_code == 404
    assert (await c.get(f"/v1/sessions/{sid}/rating", headers=other)).status_code == 404
    assert (await c.get(f"/v1/sessions/{sid}/rating")).status_code == 401


async def test_no_object_written_to_blob_store(env):
    c, h, repo, uid, sid = env
    await put(c, h, sid, {"final": False, "card": {"notes": "d"}})
    await put(c, h, sid, {"final": True, "card": card()})
    await c.get(f"/v1/sessions/{sid}/rating", headers=h)
    assert repo._blobs.list_keys("") == []


async def test_openapi_has_rating_and_no_upload_or_parse():
    app = create_app(Settings(env="test", auth_mode="fake"))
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


# ---- validate_rating seam: a thin wrapper over the evaluation engine ----


def codes(obj, final):
    return {(i.path, i.code) for i in validate_rating(obj, final=final)}


def test_validate_is_the_engine_validator_plus_size_cap():
    for c in (card(), card(change_goal=""), {"globals": {"cct": {"score": 9}}}, {"x": 1}):
        for final in (False, True):
            assert validate_rating(c, final=final) == engine_validate(c, final)
    big = {"junk": "x" * rating_mod.MAX_CARD_BYTES}
    assert ("", "too_large") in codes(big, False)


def test_validate_draft_vs_final_change_goal():
    c = card(change_goal="")
    assert validate_rating(c, final=False) == []
    assert ("change_goal", "required") in codes(c, True)
    assert validate_rating(card(), final=True) == []


def test_validate_issue_paths_carry_no_text():
    issues = validate_rating(card(notes="SECRET" * 600), final=True)
    assert issues and all("SECRET" not in i.path + i.code for i in issues)


def test_validate_shape_rules():
    assert ("globals/cct/score", "out_of_range") in codes({"globals": {"cct": {"score": 0}}}, False)
    assert ("globals/cct/score", "invalid_type") in codes(
        {"globals": {"cct": {"score": True}}}, False
    )
    assert validate_rating({"globals": {"cct": {"score": None}}, "counts": {}}, final=False) == []
    assert ("coded_span", "order") in codes({"coded_span": {"from_s": 5, "to_s": 1}}, False)
    assert codes({"notes": "x" * 3001}, False) == {("notes", "too_long")}
    assert ("", "invalid_type") in codes([], False)


def test_has_content_matches_engine_no_rating():
    for c in ({}, {"notes": " "}, card(), {"counts": {"gi": {"count": 0}}}, {"notes": "n"}):
        assert rating_mod.has_content(c) is (not is_no_rating(c))


REPO = Path(__file__).resolve().parents[2]


def test_schema_is_the_canonical_rating_schema():
    """The API validates against the pack's rating schema: byte-for-byte the web copy's content."""
    web = json.loads((REPO / "web/src/features/rating/rating.schema.json").read_text())
    assert rating_mod.load_schema() == web
    assert not (Path(rating_mod.__file__).parent / "schemas/rating.local.schema.json").exists()


def test_schema_comes_from_the_engine_with_no_env_or_pack_lookup(monkeypatch):
    monkeypatch.setenv("PROTOCOLS_DIR", "/nonexistent")
    assert rating_mod.load_schema()["properties"]
    create_app(Settings(env="test", auth_mode="fake"))  # create_app reads it at startup


def test_card_valid_for_web_schema_is_accepted_by_api_and_engine():
    """A card with globals/counts + reasons passes the API and the engine's validate_rating."""
    c = valid_card()
    assert validate_rating(c, final=True) == []
    assert validate_rating(c, final=False) == []
    assert engine_validate(c, True) == []
    # unknown pack item keys are rejected by both
    bad = {**c, "globals": {"nope": {"score": 3}}}
    assert validate_rating(bad, final=False)
    assert engine_validate(bad, False)


async def test_two_racing_final_ratings_the_second_conflicts_and_adds_no_revision(env):
    """A competing submit commits between the route's check and its write."""
    c, h, repo, uid, sid = env
    rid = "rev-winner"
    orig_list = repo.list_reports
    fired = []

    def list_then_race(u, s):  # runs inside the route's final-check (old and new code alike)
        out = orig_list(u, s)
        if not fired:
            fired.append(1)
            repo.put_rating_revision(u, s, rid, RatingDoc(card=card(), created_at=utcnow()))
            repo.update_session(
                u, s, {"rating_submitted": True}, status={"rating_submitted": True}
            )
        return out

    repo.list_reports = list_then_race
    r = await c.put(f"/v1/sessions/{sid}/rating", json={"final": True, "card": card()}, headers=h)
    assert r.status_code == 409 and r.json()["details"][0]["code"] == "rating_final", r.text
    assert repo.latest_rating(uid, sid).id == rid  # no second revision


@pytest.mark.firestore_smoke
async def test_first_run_started_after_route_read_blocks_final_in_transaction(env, hook_calls):
    """The run commits after the early session read, before the rating transaction."""
    c, h, repo, uid, sid = env
    repo.update_session(uid, sid, {"change_goal": "original"})
    orig_list = repo.list_reports
    fired = []

    def list_then_start(u, s):
        reports = orig_list(u, s)
        if not fired:
            fired.append(1)
            repo.update_session(
                u, s, {"state": "running", "first_run_id": "run-first"},
                status={"state": "running"},
            )
        return reports

    repo.list_reports = list_then_start
    r = await put(c, h, sid, {"final": True, "card": card(change_goal="replacement")})
    assert fired == [1]
    assert r.status_code == 409 and r.json()["details"][0]["code"] == "rating_final", r.text
    session = repo.get_session(uid, sid)
    assert session.first_run_id == "run-first" and session.change_goal == "original"
    assert session.rating_submitted is False and session.has_rating is False
    assert repo.get_status(uid, sid).rating_submitted is False
    assert repo.latest_rating(uid, sid) is None and hook_calls == []


def test_rating_schema_is_built_from_the_engine_protocol_and_no_schema_file_ships():
    from engine_data import MITI_DIR
    from onolys_engine import Engine

    from onolys_api.rating.schema import build_rating_schema

    protocol = Engine.load("miti").protocol()
    schema = rating_mod.load_schema()
    assert schema["properties"]["globals"]["properties"].keys() == {
        i["id"] for i in protocol.data["items"] if i["kind"] == "global"
    }
    assert not list(MITI_DIR.parents[1].rglob("rating.schema.json"))
    demo = {"id": "demo", "version": "1", "items": [
        {"id": "g1", "kind": "global", "scale": {"min": 1, "max": 3}},
        {"id": "c1", "kind": "count"},
    ]}
    built = build_rating_schema(demo)
    assert built["properties"]["globals"]["properties"]["g1"]["properties"]["score"]["maximum"] == 3
    assert list(built["properties"]["counts"]["properties"]) == ["c1"]
