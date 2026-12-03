"""POST/GET /v1/sessions: create (idempotent), list, get, status doc."""

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from helpers.auth import emulator_token
from helpers.firestore import session_paths

from onolys_api.app import create_app
from onolys_api.pipeline.presets import PresetResolver
from onolys_api.routes.sessions import CreateSessionRequest
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions import state as m
from onolys_api.sessions.creation import create_session
from onolys_api.sessions.models import IdempotencyDoc, SessionError
from onolys_api.utils.http import ClientInfo


def alice_headers():
    return {"Authorization": "Bearer " + emulator_token('alice')}


def bob_headers():
    return {"Authorization": "Bearer " + emulator_token('bob')}


STATUS_KEYS = {
    "uid", "state", "step", "progress", "error_code", "error_kind", "retries_left", "counted",
    "latest_report_version", "updated_at", "expire_at", "transcript_ready", "speaker_confirmed", "rating_submitted", "has_rating",
    "started_at", "stage_started_at", "waited_ms", "audio_s", "progress_next", "stage_expected_s",
}  # fmt: skip


@pytest.fixture
def repo(blobs, *, db_factory):
    return db_factory(blobs)


@pytest.fixture
def app(settings, blobs, repo):
    return create_app(settings, db=repo, blobs=blobs)


async def create(client, headers=None, **body):
    headers = headers if headers is not None else alice_headers()
    return await client.post("/v1/sessions", json=body, headers=headers)


async def test_create_returns_202_and_ids(client):
    r = await create(client, language="en", n_runs=2, title="Mock 1")
    assert r.status_code == 202
    body = r.json()
    assert body["session"]["status"] == "created" and len(body["session"]["id"]) >= 16
    assert set(body) == {"session"}


async def test_requires_auth(client):
    r = await client.post("/v1/sessions", json={})
    assert r.status_code == 401


async def test_status_doc_exists_before_return_written_in_the_same_batch(client, repo):
    r = await create(client)
    sid = r.json()["session"]["id"]
    st = sessions_docs.get_status(repo, "alice", sid)  # exists as soon as the call returned
    assert (st.state, st.progress, st.uid) == ("created", 0, "alice")
    assert sorted(session_paths(repo, sid)) == [f"session_status/{sid}", f"sessions/{sid}"]


async def test_status_doc_schema_has_no_text(client, repo):
    sid = (await create(client, title="PHI-LOOKING TITLE", language="en")).json()["session"]["id"]
    stored = repo.client.document(f"session_status/{sid}").get().to_dict()
    assert set(stored) == STATUS_KEYS
    assert "PHI-LOOKING TITLE" not in json.dumps(stored, default=str)
    for k, v in stored.items():
        assert not isinstance(v, (dict, list)), k
        assert not isinstance(v, str) or k in {"uid", "state", "step", "error_code", "error_kind"}


async def test_session_defaults_and_stt_resolved_once_and_stored(client, repo):
    sid = (await create(client)).json()["session"]["id"]
    s = sessions_docs.get_session(repo, "alice", sid)
    assert (s.language, s.n_runs, s.preset, s.state) == ("auto", 1, "default", "created")
    assert s.stt is not None and s.stt.provider and s.stt.model and s.stt.language == "auto"
    sid2 = (await create(client, language="ja")).json()["session"]["id"]
    assert sessions_docs.get_session(repo, "alice", sid2).stt.language == "ja"  # session language wins


async def test_unknown_preset_is_422_and_nothing_is_written(client, repo):
    r = await create(client, preset="nope")
    assert r.status_code == 422 and r.json()["details"][0]["code"] == "invalid_parameters"
    assert "nope" not in r.text
    assert sessions_docs.list_sessions(repo, "alice").items == []


@pytest.mark.parametrize(
    "body",
    [{"n_runs": 0}, {"n_runs": 6}, {"language": "english please"}, {"title": "x" * 201},
     {"n_runs": "two"}],
)  # fmt: skip
async def test_invalid_bodies_are_422(client, body):
    r = await create(client, **body)
    assert r.status_code == 422


async def test_allowlisted_preset_applies_its_stt_key(tmp_path, blobs, settings, *, db_factory):
    (tmp_path / "env").mkdir(exist_ok=True)
    routes = tmp_path / "env" / "routes.yaml"
    routes.write_text(
        "cheap: &s {litellm_id: anthropic/x, api_key_env: K}\nmid: *s\nstrong: *s\n"
        "presets:\n  default: {routes: {}}\n  fast: {routes: {}, stt: alt}\n"
    )
    (tmp_path / "stt_providers.yaml").write_text(
        "providers:\n  base: {provider: p1, model: m1, max_audio_s: 1200}\n  alt: {provider: p2, model: m2, max_audio_s: 1200}\n"
        "default: base\nby_language: {}\n"
    )

    repo = db_factory(blobs)
    app = create_app(settings.model_copy(update={'extra_presets': ("fast",), 'routes_file': str(routes)}), db=repo, blobs=blobs)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        sid = (await create(c, preset="fast", language="en")).json()["session"]["id"]
        sid2 = (await create(c)).json()["session"]["id"]
        assert (await create(c, preset="other")).status_code == 422
    s, s2 = sessions_docs.get_session(repo, "alice", sid), sessions_docs.get_session(repo, "alice", sid2)
    assert (s.preset, s.stt.provider, s.stt.model, s.stt.language) == ("fast", "p2", "m2", "en")
    assert (s2.preset, s2.stt.provider) == ("default", "p1")


# ---- idempotency ----


async def test_idempotent_replay_returns_original_and_creates_one_session(client, repo):
    h = {**alice_headers(), "Idempotency-Key": "k-1"}
    r1 = await client.post("/v1/sessions", json={"language": "en"}, headers=h)
    r2 = await client.post("/v1/sessions", json={"language": "en"}, headers=h)
    assert r1.status_code == r2.status_code == 202
    assert r1.json() == r2.json()
    assert r2.headers["idempotent-replayed"] == "true"
    assert len(sessions_docs.list_sessions(repo, "alice").items) == 1


async def test_same_key_different_body_is_409_conflict(client, repo, schema):
    h = {**alice_headers(), "Idempotency-Key": "k-2"}
    await client.post("/v1/sessions", json={"language": "en"}, headers=h)
    r = await client.post("/v1/sessions", json={"language": "fr"}, headers=h)
    assert r.status_code == 409 and r.json()["details"][0]["code"] == "conflict"
    assert len(sessions_docs.list_sessions(repo, "alice").items) == 1


async def test_idempotency_keys_are_per_user(client, repo):
    key = {"Idempotency-Key": "shared"}
    a = await client.post("/v1/sessions", json={}, headers={**alice_headers(), **key})
    b = await client.post("/v1/sessions", json={}, headers={**bob_headers(), **key})
    assert a.json() != b.json() and b.status_code == 202


async def test_expired_key_creates_a_new_session(client, repo):
    h = {**alice_headers(), "Idempotency-Key": "k-3"}
    r1 = await client.post("/v1/sessions", json={}, headers=h)
    doc = sessions_docs.get_idempotency(repo, "alice", "k-3")
    sessions_docs.delete_idempotency(repo, "alice", "k-3")
    sessions_docs.put_idempotency(repo,
        "alice", "k-3", IdempotencyDoc(body_hash=doc.body_hash, response=doc.response,
                                       created_at=datetime.now(UTC) - timedelta(hours=25))
    )  # fmt: skip
    r2 = await client.post("/v1/sessions", json={}, headers=h)
    assert r2.status_code == 202 and r2.json() != r1.json()
    assert "idempotent-replayed" not in r2.headers


async def test_no_key_no_dedup(client, repo):
    await create(client)
    await create(client)
    assert len(sessions_docs.list_sessions(repo, "alice").items) == 2


async def test_lost_idempotency_race_returns_winner_and_leaves_one_session(monkeypatch, client, repo):
    real_put = sessions_docs.put_idempotency

    def racing_put(db, uid, key, doc):  # another request stored its answer first
        real_put(db,
            uid,
            key,
            IdempotencyDoc(
                body_hash=doc.body_hash, response={"session": {"id": "winner", "status": "created"}}
            ),
        )
        return real_put(db, uid, key, doc)  # False now

    monkeypatch.setattr(sessions_docs, "put_idempotency", racing_put)
    r = await client.post("/v1/sessions", json={}, headers={**alice_headers(), "Idempotency-Key": "k-4"})
    assert r.status_code == 202 and r.json()["session"]["id"] == "winner"
    assert sessions_docs.list_sessions(repo, "alice").items == []  # our orphan was removed


async def test_overlong_key_is_422(client):
    r = await client.post("/v1/sessions", json={}, headers={**alice_headers(), "Idempotency-Key": "k" * 201})
    assert r.status_code == 422


# ---- list ----


async def test_list_newest_first_with_pagination_and_isolation(client, repo):
    ids = []
    for i in range(5):
        ids.append((await create(client, title=f"t{i}")).json()["session"]["id"])
    await create(client, headers=bob_headers(), title="bob's")
    r = await client.get("/v1/sessions?limit=2", headers=alice_headers())
    p1 = r.json()
    assert [i["id"] for i in p1["items"]] == ids[::-1][:2] and p1["next_cursor"]
    p2 = (await client.get(f"/v1/sessions?limit=2&cursor={p1['next_cursor']}", headers=alice_headers())).json()
    p3 = (await client.get(f"/v1/sessions?limit=2&cursor={p2['next_cursor']}", headers=alice_headers())).json()
    got = [i["id"] for p in (p1, p2, p3) for i in p["items"]]
    assert got == ids[::-1] and p3["next_cursor"] is None
    item = p1["items"][0]
    assert set(item) == {
        "id",
        "title",
        "status",
        "created_at",
        "latest_report_version",
        "error_code",
        "interview_id",
        "counted",
    }
    assert len((await client.get("/v1/sessions", headers=bob_headers())).json()["items"]) == 1


@pytest.mark.parametrize("q", ["limit=0", "limit=51", "limit=x", "cursor=%25%25%25"])
async def test_list_bad_params_are_422(client, q):
    await create(client)
    assert (await client.get(f"/v1/sessions?{q}", headers=alice_headers())).status_code == 422


async def test_list_cursor_of_another_users_session_leaks_nothing(client):
    """The cursor is only a position (created_at + id); the query stays scoped to the caller."""
    sid = (await create(client, headers=bob_headers())).json()["session"]["id"]
    for _ in range(3):
        await create(client, headers=bob_headers())
    page = (await client.get("/v1/sessions?limit=1", headers=bob_headers())).json()
    mine = (await create(client, headers=alice_headers())).json()["session"]["id"]
    r = await client.get(f"/v1/sessions?cursor={page['next_cursor']}", headers=alice_headers())
    assert r.status_code == 200
    assert sid not in str(r.json()) and mine not in [i["id"] for i in r.json()["items"]]


async def test_list_hides_deleting_sessions(client, repo):
    keep = (await create(client)).json()["session"]["id"]
    gone = (await create(client)).json()["session"]["id"]
    m.advance(repo, "alice", gone, to="deleting")
    assert [i["id"] for i in (await client.get("/v1/sessions", headers=alice_headers())).json()["items"]] == [
        keep
    ]
    assert (await client.get(f"/v1/sessions/{gone}", headers=alice_headers())).status_code == 404


# ---- get ----


async def test_get_session_snapshot(client, repo):
    sid = (await create(client, title="T", n_runs=3)).json()["session"]["id"]
    for to in ("uploading", "validating", "transcribing", "awaiting_input"):
        m.advance(repo, "alice", sid, to=to)
    m.advance(repo, "alice", sid, flags={"transcript_ready": True})
    r = await client.get(f"/v1/sessions/{sid}", headers=alice_headers())
    d = r.json()
    assert r.status_code == 200
    assert (d["status"], d["progress"], d["n_runs"], d["title"]) == ("awaiting_input", 40, 3, "T")
    assert d["flags"] == {"transcript_ready": True, "speaker_confirmed": False,
                          "rating_submitted": False, "has_rating": False}  # fmt: skip
    assert d["error"] is None and d["warnings"] == [] and d["latest_report_version"] is None
    assert d["links"]["self"] == f"/v1/sessions/{sid}" and "transcript" in d["links"]


async def test_get_failed_session_reports_error_code_only(client, repo):
    sid = (await create(client)).json()["session"]["id"]
    for to in ("uploading", "validating"):
        m.advance(repo, "alice", sid, to=to)
    m.advance(
        repo,
        "alice",
        sid,
        to="failed",
        error=SessionError(code="audio_unreadable", step="validate"),
    )
    d = (await client.get(f"/v1/sessions/{sid}", headers=alice_headers())).json()
    assert d["status"] == "failed" and d["error"] == {"code": "audio_unreadable"}


async def test_get_failed_session_carries_kind_and_retries_left(client, repo):
    for code, step, kind, left in (
        ("upstream_unavailable", "transcribe", "transient", 3),
        ("audio_unreadable", "validate", "user_file", 0),
    ):
        sid = (await create(client)).json()["session"]["id"]
        for to in ("uploading", "validating"):
            m.advance(repo, "alice", sid, to=to)
        m.advance(repo, "alice", sid, to="failed", error=SessionError(code=code, step=step, kind=kind))
        d = (await client.get(f"/v1/sessions/{sid}", headers=alice_headers())).json()
        assert (d["error"], d["error_kind"], d["retries_left"]) == ({"code": code}, kind, left)
    ok = (await create(client)).json()["session"]["id"]
    d = (await client.get(f"/v1/sessions/{ok}", headers=alice_headers())).json()
    assert d["error_kind"] is None and d["retries_left"] is None


async def test_get_foreign_or_missing_is_404(client):
    sid = (await create(client)).json()["session"]["id"]
    r1 = await client.get(f"/v1/sessions/{sid}", headers=bob_headers())
    r2 = await client.get("/v1/sessions/" + "0" * 32, headers=bob_headers())
    assert r1.status_code == r2.status_code == 404 and r1.json()["message"] == r2.json()["message"]


async def test_errors_validate_against_public_schema(client, schema):
    import jsonschema

    for r in (
        await create(client, preset="nope"),
        await client.get("/v1/sessions/" + "0" * 32, headers=alice_headers()),
    ):
        jsonschema.validate(r.json(), schema)


# ---- client version capture ----


async def test_client_version_header_and_user_agent_are_stored_on_the_session(client, repo):
    r = await client.post(
        "/v1/sessions", json={}, headers={**alice_headers(), "X-Client-Version": "abc123", "User-Agent": "UA/1"}
    )
    sid = r.json()["session"]["id"]
    c = sessions_docs.get_session(repo, "alice", sid).client
    assert (c.web_version, c.user_agent) == ("abc123", "UA/1")


async def test_client_body_is_stored_and_sanitized(client, repo):
    body = {
        "client": {
            "web_version": "v" * 500,
            "recorder_mime": "audio/webm\x00;codecs=opus\n",
            "audio_engine": "worklet@" + "9" * 500,
            "unknown_key": "ignored",
        }
    }
    r = await client.post("/v1/sessions", json=body, headers={**alice_headers(), "User-Agent": "U" * 500})
    assert r.status_code == 202
    c = sessions_docs.get_session(repo, "alice", r.json()["session"]["id"]).client
    assert c.recorder_mime == "audio/webm;codecs=opus"
    assert len(c.web_version) <= 64 and len(c.audio_engine) <= 100
    assert c.user_agent == "U" * 200  # trimmed
    assert ClientInfo(user_agent="Moz\x07\x00illa" + "x" * 500).user_agent.startswith("Mozilla")


async def test_bad_header_value_is_dropped_not_rejected(client, repo):
    r = await client.post("/v1/sessions", json={}, headers={**alice_headers(), "X-Client-Version": "bad value!"})
    assert r.status_code == 202
    assert sessions_docs.get_session(repo, "alice", r.json()["session"]["id"]).client.web_version is None


async def test_old_client_without_client_object_still_works(client, repo):
    r = await create(client)
    assert r.status_code == 202
    assert sessions_docs.get_session(repo, "alice", r.json()["session"]["id"]).client.web_version is None


async def test_get_session_returns_the_progress_fields(client, repo):
    sid = (await create(client)).json()["session"]["id"]
    m.advance(repo, "alice", sid, to="uploading")
    for to in ("validating", "transcribing"):
        m.advance(repo, "alice", sid, to=to)
    sessions_docs.update_session(repo, "alice", sid, {}, status={"audio_s": 400.0})
    m.advance(repo, "alice", sid, to="awaiting_input")
    d = (await client.get(f"/v1/sessions/{sid}", headers=alice_headers())).json()
    st = sessions_docs.get_status(repo, "alice", sid)
    assert d["started_at"] and d["stage_started_at"]
    assert (d["waited_ms"], d["audio_s"], d["progress_next"]) == (0, 400.0, 45)
    assert d["stage_expected_s"] is None  # awaiting_input has no timed stage
    assert d["started_at"].startswith(st.started_at.strftime("%Y-%m-%dT%H:%M:%S"))



def test_client_redeploy_replays_until_retention_boundary(repo, settings):
    now = datetime(2026, 11, 28, tzinfo=UTC)
    body = CreateSessionRequest(client=ClientInfo(web_version="before"))
    presets = PresetResolver(settings)
    def create_at(body, at):
        return create_session(
            repo, presets, {}, "alice", body.client, at,
            coded_span=body.coded_span, language=body.language, n_runs=body.n_runs,
            preset=body.preset, title=body.title, interview_id=body.interview_id,
            body_json=body.model_dump_json(exclude={"client"}), idempotency_key="deploy",
        )

    first, replayed = create_at(body, now)
    assert not replayed
    changed = body.model_copy(update={"client": ClientInfo(web_version="after")})
    replay, replayed = create_at(changed, now + timedelta(hours=24, microseconds=-1))
    assert replayed and replay == first
    assert sessions_docs.get_session(repo, "alice", first.id).client.web_version == "before"
    expired, replayed = create_at(changed, now + timedelta(hours=24))
    assert not replayed and expired.id != first.id
