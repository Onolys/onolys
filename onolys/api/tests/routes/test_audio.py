"""POST/GET /v1/sessions/{id}/audio and /audio/complete."""

import pytest
from helpers.audio import MAGIC, StubTools, alice_headers, bob_headers
from helpers.upload_requests import submit_goal

from onolys_api.app import create_app
from onolys_api.sessions import docs as sessions_docs
from onolys_api.utils.constants import MAX_UPLOAD_BYTES
from onolys_api.utils.paths import staging_key, upload_prefix

pytestmark = pytest.mark.unit


@pytest.fixture
def repo(blobs, *, db_factory):
    return db_factory(blobs)


@pytest.fixture
def app(settings, blobs, repo):
    return create_app(settings, db=repo, blobs=blobs, audio_tools=StubTools())


async def new_session(client, headers=None) -> str:
    headers = headers if headers is not None else alice_headers()
    r = await client.post("/v1/sessions", json={}, headers=headers)
    return r.json()["session"]["id"]


async def request_upload(client, sid, headers=None, **body):
    headers = headers if headers is not None else alice_headers()
    body.setdefault("size_bytes", 1000)
    return await client.post(f"/v1/sessions/{sid}/audio", json=body, headers=headers)


# ---- alias mapping (all four cases) ----


@pytest.mark.parametrize(
    ("body", "canonical"),
    [
        ({"content_type": "audio/x-m4a", "filename_ext": "m4a"}, "audio/mp4"),
        ({"content_type": "audio/mp4", "filename_ext": "m4a"}, "audio/mp4"),
        ({"content_type": "audio/mpeg", "filename_ext": "mp3"}, "audio/mpeg"),
        ({"content_type": "", "filename_ext": "wav"}, "audio/wav"),
        ({"content_type": "audio/x-wav"}, "audio/wav"),
        ({"content_type": "audio/webm;codecs=opus"}, "audio/webm"),
        ({"content_type": "audio/ogg"}, "audio/ogg"),
        ({"filename_ext": ".MP3"}, "audio/mpeg"),
    ],
)
async def test_alias_maps_to_canonical_required_headers(client, body, canonical):
    sid = await new_session(client)
    r = await request_upload(client, sid, **body)
    assert r.status_code == 200, r.text
    j = r.json()
    assert set(j) == {"upload_url", "upload_id", "required_headers"}
    assert j["required_headers"]["Content-Type"] == canonical
    assert j["required_headers"]["x-goog-content-length-range"] == f"0,{MAX_UPLOAD_BYTES}"


async def test_signed_url_targets_staging_prefix_and_state_is_uploading(client, repo):
    sid = await new_session(client)
    j = (await request_upload(client, sid, content_type="audio/mpeg")).json()
    assert f"uploads/alice/{sid}/{j['upload_id']}" in j["upload_url"]
    assert sessions_docs.get_session(repo, "alice", sid).state == "uploading"
    assert sessions_docs.get_status(repo, "alice", sid).state == "uploading"


@pytest.mark.parametrize(
    "body",
    [
        {"content_type": "video/mp4", "filename_ext": "mp4"},
        {"content_type": "application/pdf"},
        {"content_type": "", "filename_ext": "txt"},
        {"content_type": "", "filename_ext": ""},
    ],
)
async def test_unsupported_audio_422(client, repo, body):
    sid = await new_session(client)
    r = await request_upload(client, sid, **body)
    assert r.status_code == 422
    assert r.json()["details"][0]["code"] == "unsupported_audio"
    assert sessions_docs.get_session(repo, "alice", sid).state == "created"


async def test_unsupported_audio_logs_no_filename_text(client, caplog):
    sid = await new_session(client)
    with caplog.at_level("WARNING"):
        r = await request_upload(client, sid, content_type="audio/USER-NAME", filename_ext=".USER-NAME")
    assert r.status_code == 422
    (record,) = [x for x in caplog.records if x.getMessage() == "api_error"]
    assert "USER-NAME" not in str(record.fields)
    assert "unrecognised (9 chars)" in record.fields["detail"]


async def test_audio_too_large_422(client):
    sid = await new_session(client)
    r = await request_upload(client, sid, content_type="audio/wav", size_bytes=MAX_UPLOAD_BYTES + 1)
    assert r.status_code == 422 and r.json()["details"][0]["code"] == "audio_too_large"
    ok = await request_upload(client, sid, content_type="audio/wav", size_bytes=MAX_UPLOAD_BYTES)
    assert ok.status_code == 200


async def test_size_must_be_positive(client):
    sid = await new_session(client)
    r = await request_upload(client, sid, content_type="audio/wav", size_bytes=0)
    assert r.status_code == 422 and r.json()["details"][0]["code"] == "invalid_parameters"


async def test_second_request_gets_fresh_url_and_drops_old_staged_object(client, blobs):
    sid = await new_session(client)
    first = (await request_upload(client, sid, content_type="audio/wav")).json()
    blobs.put_bytes(f"uploads/alice/{sid}/{first['upload_id']}", MAGIC["wav"])
    second = (await request_upload(client, sid, content_type="audio/wav")).json()
    assert second["upload_id"] != first["upload_id"]
    assert blobs.list_keys(f"uploads/alice/{sid}/") == []


async def test_reissue_cleans_up_only_the_reservation_it_replaces(client, blobs):
    sid = await new_session(client)
    first = (await request_upload(client, sid, content_type="audio/wav")).json()
    second = (await request_upload(client, sid, content_type="audio/wav")).json()
    old_key = staging_key("alice", sid, first["upload_id"])
    blobs.put_bytes(old_key, MAGIC["wav"])  # a late PUT from an already superseded URL
    blobs.put_bytes(staging_key("alice", sid, second["upload_id"]), MAGIC["wav"])
    reissued = await request_upload(client, sid, content_type="audio/wav")
    assert reissued.status_code == 200, reissued.text
    assert blobs.list_keys(upload_prefix("alice", sid)) == [old_key]


async def test_upload_not_allowed_once_validating(client):
    sid = await new_session(client)
    await request_upload(client, sid, content_type="audio/wav")
    key = (
        await client.post(
            f"/v1/sessions/{sid}/audio",
            json={"content_type": "audio/wav", "size_bytes": 5},
            headers=alice_headers(),
        )
    ).json()["upload_id"]
    app_blobs = client._transport.app.state.db.blobs
    app_blobs.put_bytes(f"uploads/alice/{sid}/{key}", MAGIC["wav"])
    await submit_goal(client, sid, alice_headers())
    assert (await client.post(f"/v1/sessions/{sid}/audio/complete", headers=alice_headers())).status_code == 202
    r = await request_upload(client, sid, content_type="audio/wav")
    assert r.status_code == 409 and r.json()["details"][0]["code"] == "invalid_state"


async def test_other_users_session_is_404(client):
    sid = await new_session(client)
    assert (
        await request_upload(client, sid, headers=bob_headers(), content_type="audio/wav")
    ).status_code == 404
    assert (await client.post(f"/v1/sessions/{sid}/audio/complete", headers=bob_headers())).status_code == 404
    assert (await client.get(f"/v1/sessions/{sid}/audio", headers=bob_headers())).status_code == 404


async def test_requires_auth(client):
    sid = await new_session(client)
    for call in (
        client.post(f"/v1/sessions/{sid}/audio", json={"size_bytes": 1}),
        client.post(f"/v1/sessions/{sid}/audio/complete"),
        client.get(f"/v1/sessions/{sid}/audio"),
    ):
        assert (await call).status_code == 401


# ---- complete ----


async def test_complete_returns_202_enqueues_validate_and_sets_validating(client, app, repo, blobs):
    sid = await new_session(client)
    j = (await request_upload(client, sid, content_type="audio/wav")).json()
    put = await client.put(
        j["upload_url"].removeprefix("http://localhost:8000"),
        content=MAGIC["wav"], headers=j["required_headers"],
    )  # fmt: skip
    assert put.status_code == 200
    await submit_goal(client, sid, alice_headers())
    r = await client.post(f"/v1/sessions/{sid}/audio/complete", headers=alice_headers())
    assert r.status_code == 202
    assert r.json() == {"session": {"id": sid, "status": "validating"}}
    assert sessions_docs.get_status(repo, "alice", sid).state == "validating"
    assert [(p.kind, p.sid) for p in app.state.queue.pending] == [("validate", sid)]


async def test_complete_twice_is_idempotent(client, app):
    sid = await new_session(client)
    j = (await request_upload(client, sid, content_type="audio/wav")).json()
    app.state.db.blobs.put_bytes(f"uploads/alice/{sid}/{j['upload_id']}", MAGIC["wav"])
    await submit_goal(client, sid, alice_headers())
    for _ in range(2):
        assert (
            await client.post(f"/v1/sessions/{sid}/audio/complete", headers=alice_headers())
        ).status_code == 202
    assert len(app.state.queue.pending) == 1  # task-name dedup


async def test_complete_enqueue_failure_is_503_and_retryable(client, app):
    sid = await new_session(client)
    j = (await request_upload(client, sid, content_type="audio/wav")).json()
    app.state.db.blobs.put_bytes(f"uploads/alice/{sid}/{j['upload_id']}", MAGIC["wav"])
    await submit_goal(client, sid, alice_headers())
    real = app.state.queue.enqueue

    def boom(*a, **k):
        raise RuntimeError("queue down")

    app.state.queue.enqueue = boom
    r = await client.post(f"/v1/sessions/{sid}/audio/complete", headers=alice_headers())
    assert r.status_code == 503 and r.json()["details"][0]["code"] == "upstream_unavailable"
    app.state.queue.enqueue = real
    r = await client.post(f"/v1/sessions/{sid}/audio/complete", headers=alice_headers())
    assert r.status_code == 202


async def test_complete_requires_final_goal_before_charging_or_queueing(client, app, repo, blobs):
    sid = await new_session(client)
    upload_id = (await request_upload(client, sid, content_type="audio/wav")).json()["upload_id"]
    blobs.put_bytes(staging_key("alice", sid, upload_id), MAGIC["wav"])
    saved = await client.put(
        f"/v1/sessions/{sid}/rating",
        json={"final": False, "card": {"change_goal": "Walk more"}},
        headers=alice_headers(),
    )
    assert saved.status_code == 202

    r = await client.post(f"/v1/sessions/{sid}/audio/complete", headers=alice_headers())
    assert r.status_code == 409 and r.json()["details"][0]["code"] == "change_goal_required"
    assert r.json()["message"] == "Save a final change goal before completing the upload."
    session = sessions_docs.get_session(repo, "alice", sid)
    assert session.state == "uploading" and session.charge is None
    assert app.state.queue.pending == []

    await submit_goal(client, sid, alice_headers())
    r = await client.post(f"/v1/sessions/{sid}/audio/complete", headers=alice_headers())
    assert r.status_code == 202


async def test_repeat_complete_requires_a_final_goal_while_validating(client, app, repo, blobs):
    sid = await new_session(client)
    upload_id = (await request_upload(client, sid, content_type="audio/wav")).json()["upload_id"]
    blobs.put_bytes(staging_key("alice", sid, upload_id), MAGIC["wav"])
    sessions_docs.update_session(repo, "alice", sid, {"state": "validating"})

    response = await client.post(f"/v1/sessions/{sid}/audio/complete", headers=alice_headers())

    assert response.status_code == 409
    assert response.json()["details"][0]["code"] == "change_goal_required"
    assert app.state.queue.pending == []
    session = sessions_docs.get_session(repo, "alice", sid)
    assert session.state == "validating" and session.charge is None


async def test_complete_without_upload_request_is_409(client):
    sid = await new_session(client)
    r = await client.post(f"/v1/sessions/{sid}/audio/complete", headers=alice_headers())
    assert r.status_code == 409 and r.json()["details"][0]["code"] == "invalid_state"


async def test_complete_without_uploaded_object_is_409(client, repo):
    sid = await new_session(client)
    await request_upload(client, sid, content_type="audio/wav")
    r = await client.post(f"/v1/sessions/{sid}/audio/complete", headers=alice_headers())
    assert r.status_code == 409 and r.json()["details"][0]["code"] == "invalid_state"
    assert sessions_docs.get_session(repo, "alice", sid).state == "uploading"


# ---- GET audio ----


async def test_get_audio_before_validation_is_404(client):
    sid = await new_session(client)
    assert (await client.get(f"/v1/sessions/{sid}/audio", headers=alice_headers())).status_code == 404


async def test_get_audio_returns_signed_read_of_the_original(client, app, blobs):
    from onolys_api.sessions.models import RecordingDoc

    sid = await new_session(client)
    key = f"alice/{sid}/audio/original.m4a"
    blobs.put_bytes(key, b"x")
    sessions_docs.add_recording(app.state.db,
        "alice", sid, "original", RecordingDoc(gcs_uri=blobs.uri(key), format="m4a")
    )
    r = await client.get(f"/v1/sessions/{sid}/audio", headers=alice_headers())
    assert r.status_code == 200
    j = r.json()
    assert key in j["url"] and "expires_at" in j
    got = await client.get(j["url"].removeprefix("http://localhost:8000"))
    assert got.status_code == 200 and got.content == b"x"


@pytest.mark.parametrize("gone", ["deleting", "removed"])
async def test_complete_after_delete_purges_the_late_staged_blob(client, repo, blobs, gone):
    """A signed PUT landing after the DELETE leaves a staged object: `complete` removes it."""
    from onolys_api.sessions.deletion import delete_session_data
    from onolys_api.sessions.state import advance
    from onolys_api.utils.paths import staging_key

    sid = await new_session(client)
    upload_id = (await request_upload(client, sid, content_type="audio/wav")).json()["upload_id"]
    if gone == "removed":
        delete_session_data(repo, blobs, "alice", sid)
    else:
        advance(repo, "alice", sid, to="deleting")
    key = staging_key("alice", sid, upload_id)
    blobs.put_bytes(key, MAGIC["wav"], "audio/wav")  # the client's PUT, after the delete
    r = await client.post(f"/v1/sessions/{sid}/audio/complete", headers=alice_headers())
    assert r.status_code == 404
    assert not blobs.exists(key)
