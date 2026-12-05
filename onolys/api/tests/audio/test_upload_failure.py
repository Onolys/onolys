"""A file-check failure is an UPLOAD failure (nothing
left but a data-free status stub); any later failure keeps the user's data."""

import re
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from helpers.audio import MAGIC, OK, StubTools, alice_headers, run_validate, tiny_wav
from helpers.firestore import session_paths

from onolys_api.audio.ffmpeg import ProbeResult
from onolys_api.external.cloud_tasks.queue import TaskPayload
from onolys_api.external.firestore.store import NotFoundError
from onolys_api.runs import docs as run_docs
from onolys_api.sessions import deletion as sessions_deletion
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.deletion import delete_session_data
from onolys_api.tasks.errors import PermanentError
from onolys_api.tasks.handlers import HANDLER_SPECS, HandlerSpec
from onolys_api.usage import docs as usage_docs
from onolys_api.utils.constants import MAX_UPLOAD_BYTES

pytestmark = pytest.mark.unit
INFRA = Path(__file__).resolve().parents[3] / "infra/modules/runtime-core/main.tf"


@pytest.fixture
def repo(blobs, *, db_factory):
    return db_factory(blobs)


# (case id, bytes, tools, size override, expected code)
CASES = {
    "audio_too_large": (MAGIC["wav"], StubTools(probe=OK), None, "audio_too_large"),
    "unsupported_audio": (b"not audio at all" * 4, StubTools(probe=OK), None, "unsupported_audio"),
    "audio_unreadable": (MAGIC["wav"], StubTools(probe_error=True), None, "audio_unreadable"),
    "audio_too_long": (
        MAGIC["wav"], StubTools(probe=ProbeResult(duration_s=21 * 60.0, audio_streams=1)),
        None, "audio_too_long",
    ),
}  # fmt: skip


def assert_discarded(repo, blobs, sid, code):
    with pytest.raises(NotFoundError):
        sessions_docs.get_session(repo, "alice", sid)
    assert session_paths(repo, sid) == [f"session_status/{sid}"]  # no session doc, no subcollections
    assert blobs.list_keys(f"uploads/alice/{sid}/") == []
    assert blobs.list_keys(f"alice/{sid}/") == []
    st = sessions_docs.get_status(repo, "alice", sid)
    assert (st.state, st.error_code) == ("upload_failed", code)
    left = (st.expire_at - st.updated_at).total_seconds()
    assert abs(left - timedelta(days=7).total_seconds()) < 5
    stored = repo.client.document(f"session_status/{sid}").get().to_dict()  # no user data, no progress, no step
    assert {k for k, v in stored.items() if v not in (None, 0, False)} == {
        "uid", "state", "error_code", "updated_at", "expire_at",
    }  # fmt: skip


@pytest.mark.parametrize("name", list(CASES))
async def test_file_check_failure_discards_session_and_keeps_only_a_stub(
    settings, repo, blobs, name
):
    data, tools, size, code = CASES[name]
    before = usage_docs.get_usage_month(repo, "alice", "2026-01")
    if code == "audio_too_large":  # the staged object is over the limit (never uploaded for real)
        real_size = blobs.size
        blobs.size = lambda k: MAX_UPLOAD_BYTES + 1 if k.startswith("uploads/") else real_size(k)  # type: ignore[method-assign]
    app, sid = await run_validate(settings, repo, blobs, data, tools, size=size)
    assert_discarded(repo, blobs, sid, code)
    assert usage_docs.get_usage_month(repo, "alice", "2026-01") == before  # nothing counted
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        assert (await c.get(f"/v1/sessions/{sid}", headers=alice_headers())).status_code == 404
        listed = (await c.get("/v1/sessions", headers=alice_headers())).json()
        assert sid not in [s["id"] for s in listed["items"]]
    # upload-failed stubs are not retryable
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        assert (await c.post(f"/v1/sessions/{sid}/retry", headers=alice_headers())).status_code == 404


async def test_discard_removes_recordings_and_runs_too(repo):
    from onolys_api.runs.docs import RunDoc
    from onolys_api.sessions.models import RecordingDoc, SessionDoc, SessionStatusDoc

    sessions_docs.create_session(repo, "alice", "s1", SessionDoc(uid="alice"), SessionStatusDoc(uid="alice"))
    sessions_docs.add_recording(repo, "alice", "s1", "original", RecordingDoc(gcs_uri="gs://b/x"))
    run_docs.create_run(repo,
        "alice",
        "s1",
        "r1",
        RunDoc(
            change_goal="",
            clinician_speaker="S1",
            language="en",
            transcript_sha256="test-hash",
            uid="alice",
            session_id="s1",
            run_id="r1",
        ),
    )
    sessions_deletion.discard_failed_upload(repo, "alice", "s1", "audio_unreadable")
    assert session_paths(repo, "s1") == ["session_status/s1"]
    with pytest.raises(NotFoundError):
        sessions_deletion.discard_failed_upload(repo, "alice", "s1", "audio_unreadable") or sessions_docs.get_session(repo,
            "alice", "s1"
        )


async def test_validated_upload_that_fails_transcription_keeps_everything(settings, repo, blobs):
    import httpx as _h

    from onolys_api.app import create_app

    app = create_app(settings, db=repo, blobs=blobs, audio_tools=StubTools(probe=OK))

    def boom(ctx):
        raise PermanentError("transcription_failed")

    app.state.runner.handlers["transcribe"] = HandlerSpec(step="transcribe", failure_stage="stt").bind(boom)
    calls: list[str] = []
    real = blobs.delete_prefix
    blobs.delete_prefix = lambda p: (calls.append(p), real(p))[1]  # type: ignore[method-assign]
    async with _h.AsyncClient(transport=_h.ASGITransport(app=app), base_url="http://t") as c:
        sid = (await c.post("/v1/sessions", json={}, headers=alice_headers())).json()["session"]["id"]
        up = (
            await c.post(
                f"/v1/sessions/{sid}/audio",
                json={"content_type": "audio/wav", "size_bytes": len(tiny_wav())},
                headers=alice_headers(),
            )
        ).json()
        blobs.put_bytes(f"uploads/alice/{sid}/{up['upload_id']}", tiny_wav())
        await c.post(f"/v1/sessions/{sid}/audio/complete", headers=alice_headers())
    app.state.queue.drain()
    s = sessions_docs.get_session(repo, "alice", sid)
    assert (s.state, s.error.code, s.error.step) == ("failed", "transcription_failed", "transcribe")
    assert blobs.exists(f"alice/{sid}/audio/original.wav")
    assert blobs.exists(f"alice/{sid}/audio/canonical.flac")
    assert len(sessions_docs.list_recordings(repo, "alice", sid)) == 1
    # only the successful-validation staging cleanup ran: no purge of audio after the failure
    assert all(p.startswith("uploads/") for p in calls), calls


async def test_transient_validate_error_keeps_data(settings, repo, blobs):
    """A non-file-check failure of validate (internal) deletes nothing and is a normal failure."""
    app, sid = await run_validate(settings, repo, blobs, tiny_wav(), StubTools(probe=OK))
    sessions_docs.update_session(repo, "alice", sid, {"steps.validate.status": "pending", "state": "validating"})

    def fn(ctx):
        raise PermanentError("internal_error")

    app.state.runner.handlers["validate"] = HANDLER_SPECS["validate"].bind(fn)
    app.state.runner.handle(TaskPayload(kind="validate", uid="alice", sid=sid))
    assert sessions_docs.get_session(repo, "alice", sid).state == "failed"
    assert blobs.exists(f"alice/{sid}/audio/original.wav")


async def test_successful_validation_still_removes_staged_object(settings, repo, blobs):
    _, sid = await run_validate(settings, repo, blobs, tiny_wav(), StubTools(probe=OK))
    assert blobs.list_keys(f"uploads/alice/{sid}/") == []
    assert sessions_docs.get_session(repo, "alice", sid).state == "transcribing"


async def test_delete_still_sweeps_everything(settings, repo, blobs):
    _, sid = await run_validate(settings, repo, blobs, tiny_wav(), StubTools(probe=OK))
    assert delete_session_data(repo, blobs, "alice", sid) is True
    assert blobs.list_keys(f"alice/{sid}/") == [] and session_paths(repo, sid) == []


def test_status_stub_expiry_is_a_firestore_ttl_policy():
    tf = INFRA.read_text()
    m = re.search(
        r'resource "google_firestore_field" "[^"]+" \{[^}]*collection\s*=\s*"session_status"'
        r'[^}]*field\s*=\s*"expire_at"[^}]*ttl_config \{\}',
        tf,
    )
    assert m, "session_status.expire_at needs a TTL policy"
