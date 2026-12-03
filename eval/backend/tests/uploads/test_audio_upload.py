"""Signed-URL recording uploads: start, complete, redelivery and failure recovery."""

import asyncio
import json
from urllib.parse import urlsplit

import httpx
import pytest
from helpers.app import AUTH, ENV, client
from helpers.uploads import start_direct, transcript, upload_recording
from onolys_api.utils.constants import MAX_UPLOAD_BYTES
from onolys_engine import MAX_CHANGE_GOAL_CHARS

from onolys_eval_backend.config import EvalConfig
from onolys_eval_backend.uploads.common import read_json


def test_audio_start_poll_complete_and_terminal_redelivery(services):
    c = client(services=services)
    body = upload_recording(c, services, "session.wav", b"RIFF1234WAVEdata", "audio/wav")
    uid = body["upload_id"]
    assert body["status"] == "transcribing"
    assert services.enqueued == [("transcribe", {"upload_id": uid}, 0)]

    def task():
        return c.post("/tasks/transcribe", headers=AUTH, json={"upload_id": uid})

    assert task().status_code == 200
    assert len(services.stt.starts) == 1 and services.stt.polls == []
    assert services.stt.starts[0][0].uri == services.blobs.uri(f"eval-uploads/{uid}/input.wav")
    assert services.enqueued[-1] == ("transcribe", {"upload_id": uid, "n": 1}, 15)
    assert task().status_code == 200
    assert len(services.stt.starts) == 1 and services.stt.polls == ["opaque-handle"]
    services.stt.complete = True
    assert task().status_code == 200
    saved = services.repository.get_upload(uid)
    assert saved["status"] == "awaiting_speakers" and saved["stt_run"]["provider"] == "fake"
    actual = read_json(services.session_bucket, saved["transcript_path"])
    assert "run" not in actual and "provider" not in actual
    assert actual["turns"][0]["text"] == transcript()["turns"][0]["text"]
    before = len(services.enqueued)
    assert task().status_code == 200
    assert len(services.enqueued) == before and len(services.stt.polls) == 2


def test_direct_audio_upload_signed_url_then_complete_enqueues_transcription(services, monkeypatch):
    c = client(services=services)
    started = start_direct(c, size=200 * 1024 * 1024, change_goal="goal")
    assert started.status_code == 200, started.text
    body = started.json()
    uid = body["upload_id"]
    assert body["status"] == "awaiting_upload" and body["upload"]["method"] == "PUT"
    assert urlsplit(body["upload"]["url"]).path.endswith(f"eval-uploads/{uid}/input.wav")
    assert set(body["upload"]) == {"url", "method", "headers"}
    assert body["upload"]["headers"] == {
        "Content-Type": "audio/wav",
        "x-goog-content-length-range": f"1,{MAX_UPLOAD_BYTES}",
        "x-goog-if-generation-match": "0",
    }
    assert services.repository.get_upload(uid)["owner_uid"] == "alice"
    assert services.enqueued == []
    path = f"eval-uploads/{uid}/input.wav"
    # Not uploaded yet.
    assert c.post(f"/v1/uploads/{uid}/complete", headers=AUTH).status_code == 409
    services.session_bucket.put_bytes(path, b"RIFF\x00\x00\x00\x00WAVEdata", content_type="audio/wav")
    reads = []
    original = services.blobs.read_range

    def read_range(key, start, length):
        reads.append((key, start, length))
        return original(key, start, length)

    monkeypatch.setattr(services.blobs, "read_range", read_range)
    done = c.post(f"/v1/uploads/{uid}/complete", headers=AUTH)
    assert reads == [(path, 0, 16)]
    assert done.status_code == 200 and done.json()["status"] == "transcribing"
    assert services.enqueued == [("transcribe", {"upload_id": uid}, 0)]
    again = c.post(f"/v1/uploads/{uid}/complete", headers=AUTH)  # idempotent
    assert again.status_code == 200 and len(services.enqueued) == 1
    assert c.post("/tasks/transcribe", headers=AUTH, json={"upload_id": uid}).status_code == 200
    assert services.stt.starts[0][0].uri == services.blobs.uri(path)


def test_direct_audio_upload_rejects_wrong_bytes_and_bad_requests(services):
    c = client(services=services)
    uid = start_direct(c).json()["upload_id"]
    services.session_bucket.put_bytes(
        f"eval-uploads/{uid}/input.wav", b"not audio at all....", content_type="audio/wav"
    )
    assert c.post(f"/v1/uploads/{uid}/complete", headers=AUTH).status_code == 422
    assert services.repository.get_upload(uid)["status"] == "failed" and services.enqueued == []
    for bad in (
        {"filename": "x.exe"},
        {"size": 0},
        {"size": 301 * 1024 * 1024},
        {"change_goal": "g" * (MAX_CHANGE_GOAL_CHARS + 1)},
        {"extra": 1},
    ):
        assert start_direct(c, **bad).status_code in {413, 415, 422}, bad


@pytest.mark.parametrize("path", ["/v1/uploads/audio", "/v1/uploads/missing/speakers"])
def test_upload_json_is_bounded_before_route_dispatch(path, services):
    from onolys_eval_backend.constants import MAX_JSON_BODY_BYTES

    uploads = services.repository.uploads
    before = {doc.id for doc in uploads.stream()}

    async def chunks():
        yield b'{"metadata":"'
        yield b"x" * MAX_JSON_BODY_BYTES
        yield b'"}'

    async def post():
        transport = httpx.ASGITransport(app=client(services=services).app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as http:
            return await http.post(
                path,
                content=chunks(),
                headers={
                    **AUTH,
                    "Content-Type": "application/json",
                    "Origin": ENV["CORS_ORIGINS"],
                },
            )

    response = asyncio.run(post())
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "upload_too_large"
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["access-control-allow-origin"] == ENV["CORS_ORIGINS"]
    assert {doc.id for doc in uploads.stream()} == before
    assert services.session_bucket.list_keys("") == []
    assert services.enqueued == []


def test_slow_storage_does_not_block_other_requests(services):
    # B7: a blocking bucket write runs off the event loop, so /healthz answers meanwhile.
    import threading

    from helpers.app import ENV, TASK_CLAIMS, Verifier

    from onolys_eval_backend import create_app

    entered, release = threading.Event(), threading.Event()
    original = services.session_bucket.put_bytes

    def slow(*args, **kwargs):
        entered.set()
        assert release.wait(5)
        return original(*args, **kwargs)

    services.session_bucket.put_bytes = slow
    app = create_app(EvalConfig(**ENV), services=services, task_verifier=Verifier(TASK_CLAIMS),
        verifier=Verifier({"sub": "alice", "email": "alice@example.com", "email_verified": True}),
    )
    import asyncio

    import httpx

    async def scenario():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as http:
            post = asyncio.create_task(
                http.post(
                    "/v1/uploads",
                    headers=AUTH,
                    files={"file": ("s.json", json.dumps(transcript()).encode(), "application/json")},
                )
            )
            assert await asyncio.to_thread(entered.wait, 1)
            assert (await http.get("/healthz", headers=AUTH)).status_code == 200
            release.set()
            assert (await post).status_code == 200

    asyncio.run(scenario())


def test_direct_completion_retries_failed_enqueue_without_losing_work(services):
    c = client(services=services)
    uid = start_direct(c).json()["upload_id"]
    services.session_bucket.put_bytes(f"eval-uploads/{uid}/input.wav", b"RIFF1234WAVEdata", content_type="audio/wav")
    enqueue = services.queue.enqueue

    def unavailable(*args, **kwargs):
        raise RuntimeError("queue unavailable")

    services.queue.enqueue = unavailable
    with pytest.raises(RuntimeError, match="queue unavailable"):
        c.post(f"/v1/uploads/{uid}/complete", headers=AUTH)
    services.queue.enqueue = enqueue
    assert c.post(f"/v1/uploads/{uid}/complete", headers=AUTH).status_code == 200
    assert len(services.enqueued) == 1


def test_direct_completion_recovers_after_accepted_task_record_failure(services):
    c = client(services=services)
    uid = start_direct(c).json()["upload_id"]
    services.session_bucket.put_bytes(f"eval-uploads/{uid}/input.wav", b"RIFF1234WAVEdata", content_type="audio/wav")
    update = services.repository.update_upload

    def crash_record(upload_id, patch):
        if patch.get("initial_task_enqueued"):
            raise RuntimeError("record unavailable")
        return update(upload_id, patch)

    services.repository.update_upload = crash_record
    with pytest.raises(RuntimeError, match="record unavailable"):
        c.post(f"/v1/uploads/{uid}/complete", headers=AUTH)
    assert len(services.enqueued) == 1
    services.repository.update_upload = update
    assert c.post(f"/v1/uploads/{uid}/complete", headers=AUTH).status_code == 200
    assert len(services.enqueued) == 1


def test_delayed_second_completion_does_not_regress_finished_transcription(services):
    c = client(services=services)
    uid = start_direct(c).json()["upload_id"]
    services.session_bucket.put_bytes(f"eval-uploads/{uid}/input.wav", b"RIFF1234WAVEdata", content_type="audio/wav")
    size = services.session_bucket.size

    def second_completes_first(path):
        services.session_bucket.size = size
        assert c.post(f"/v1/uploads/{uid}/complete", headers=AUTH).status_code == 200
        services.repository.update_upload(uid, {"status": "ready"})
        return size(path)

    services.session_bucket.size = second_completes_first
    response = c.post(f"/v1/uploads/{uid}/complete", headers=AUTH)
    assert response.json()["status"] == "ready"
    assert services.repository.get_upload(uid)["status"] == "ready"
    assert len(services.enqueued) == 1
