"""Upload concurrency."""


import hashlib

import pytest
from helpers.audio import alice_headers, tiny_wav
from helpers.upload_requests import RecordingQueue, _staged_session  # noqa: F401

from onolys_api.audio import uploads
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions import lifecycle as sessions_lifecycle
from onolys_api.utils.paths import staging_key

pytestmark = pytest.mark.unit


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
    (rec,) = sessions_docs.list_recordings(repo, "alice", sid)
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
            sessions_docs.update_session(repo,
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
    assert sessions_docs.get_session(repo, "alice", sid).state == "uploading"  # not stuck in validating
    assert q.payloads == []  # no validate task for an upload that is gone


async def test_delayed_reissue_keeps_the_newer_staged_upload(settings, blobs, monkeypatch, *, db_factory):
    repo = db_factory(blobs)
    recording = tiny_wav()
    _, client, sid, original_id = await _staged_session(settings, repo, blobs, recording)
    transition = sessions_lifecycle.transition_session
    newer_id = None

    def commit_then_stage_newer_upload(db, uid, sid, plan, children=()):
        nonlocal newer_id
        previous = transition(db, uid, sid, plan, children)
        # The first reissue has committed. Finish a second reissue and its PUT before
        # letting the first reissue proceed to storage cleanup.
        monkeypatch.setattr(sessions_lifecycle, "transition_session", transition)
        _, newer_id = uploads.request_upload(db, blobs, uid, sid, "audio/wav", "wav", len(recording))
        blobs.put_bytes(staging_key(uid, sid, newer_id), recording)
        return previous

    monkeypatch.setattr(sessions_lifecycle, "transition_session", commit_then_stage_newer_upload)
    reissued = await client.post(
        f"/v1/sessions/{sid}/audio",
        json={"content_type": "audio/wav", "size_bytes": len(recording)},
        headers=alice_headers(),
    )
    completed = await client.post(f"/v1/sessions/{sid}/audio/complete", headers=alice_headers())
    await client.aclose()

    assert reissued.status_code == 200, reissued.text
    assert newer_id is not None and newer_id != reissued.json()["upload_id"]
    assert not blobs.exists(staging_key("alice", sid, original_id))
    assert blobs.exists(staging_key("alice", sid, newer_id))
    assert completed.status_code == 202, completed.text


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
    s = sessions_docs.get_session(repo, "alice", sid)
    assert s.state == "uploading" and s.upload.upload_id == upload_id
