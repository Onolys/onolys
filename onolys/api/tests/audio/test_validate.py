"""The `validate` step: each rejection code and warning, success layout. ffprobe and
ffmpeg are stubbed; fixtures are tiny generated files."""


import pytest
from helpers.audio import MAGIC, OK, DeletingTools, StubTools, alice_headers, run_validate, tiny_wav
from helpers.upload_requests import _staged_session, submit_goal

from onolys_api.audio.ffmpeg import ProbeResult
from onolys_api.external.firestore.store import NotFoundError
from onolys_api.sessions import docs as sessions_docs
from onolys_api.utils.constants import MAX_UPLOAD_BYTES

pytestmark = pytest.mark.unit


@pytest.fixture
def repo(blobs, *, db_factory):
    return db_factory(blobs)


def assert_failed(repo, blobs, sid, code):
    """A file-check failure is an upload failure: no session is left."""
    with pytest.raises(NotFoundError):
        sessions_docs.get_session(repo, "alice", sid)
    st = sessions_docs.get_status(repo, "alice", sid)
    assert st.state == "upload_failed" and st.error_code == code
    assert blobs.list_keys(f"uploads/alice/{sid}/") == []  # object removed
    assert blobs.list_keys(f"alice/{sid}/") == []


async def test_old_validation_without_final_goal_keeps_audio_and_refunds(
    settings, repo, blobs, monkeypatch,
):
    app, client, sid, upload_id = await _staged_session(settings, repo, blobs, tiny_wav())
    try:
        r = await client.post(f"/v1/sessions/{sid}/audio/complete", headers=alice_headers())
    finally:
        await client.aclose()
    assert r.status_code == 202
    sessions_docs.update_session(repo, "alice", sid, {"change_goal": " "})

    def unexpected_download(*args):
        pytest.fail("Validation tried to download audio without a final goal")

    monkeypatch.setattr(blobs, "download_to", unexpected_download)
    app.state.queue.drain()

    session = sessions_docs.get_session(repo, "alice", sid)
    assert (session.state, session.error.step, session.error.code) == (
        "failed", "validate", "internal_error",
    )
    assert session.charge.state == "refunded"
    assert blobs.exists(f"uploads/alice/{sid}/{upload_id}")
    assert f"{sid}-transcribe" not in app.state.queue.seen


async def test_success_layout_recording_and_next_step(settings, repo, blobs, caplog):
    tools = StubTools(probe=OK)
    with caplog.at_level("INFO", logger="onolys_api.events"):
        app, sid = await run_validate(settings, repo, blobs, tiny_wav(), tools)
    s = sessions_docs.get_session(repo, "alice", sid)
    assert s.state == "transcribing" and s.warnings == []
    assert s.steps["validate"].status == "done"
    assert blobs.list_keys(f"uploads/alice/{sid}/") == []  # staged object deleted
    assert blobs.list_keys(f"alice/{sid}/") == [
        f"alice/{sid}/audio/canonical.flac",
        f"alice/{sid}/audio/original.wav",
    ]
    assert blobs.get_bytes(f"alice/{sid}/audio/original.wav") == tiny_wav()
    (rec,) = sessions_docs.list_recordings(repo, "alice", sid)
    assert rec.gcs_uri == blobs.uri(f"alice/{sid}/audio/original.wav")
    assert (rec.format, rec.size, rec.duration_ms) == ("wav", len(tiny_wav()), 900_000)
    assert len(rec.sha256) == 64
    assert tools.transcoded == [("in.bin", None)]
    assert f"{sid}-transcribe" in app.state.queue.seen  # enqueued
    (event,) = [r.fields for r in caplog.records if r.getMessage() == "upload_validated"]
    assert (event["session_id"], event["step"], event["status"]) == (sid, "validate", "done")


@pytest.mark.parametrize("fmt", ["mp3", "wav", "m4a", "webm", "ogg"])
async def test_each_allowed_format_is_kept_as_original_ext(settings, repo, blobs, fmt):
    _, sid = await run_validate(settings, repo, blobs, MAGIC[fmt], StubTools(probe=OK))
    assert blobs.exists(f"alice/{sid}/audio/original.{fmt}")
    assert sessions_docs.get_session(repo, "alice", sid).state == "transcribing"


async def test_too_large_by_object_size(settings, repo, blobs, monkeypatch):
    monkeypatch.setattr(blobs, "size", lambda key: MAX_UPLOAD_BYTES + 1)
    tools = StubTools(probe=OK)
    _, sid = await run_validate(settings, repo, blobs, MAGIC["wav"], tools)
    assert_failed(repo, blobs, sid, "audio_too_large")
    assert tools.probed == []  # rejected before any work


async def test_bad_magic_bytes_unsupported_audio(settings, repo, blobs):
    tools = StubTools(probe=OK)
    _, sid = await run_validate(settings, repo, blobs, b"%PDF-1.7 not audio at all......", tools)
    assert_failed(repo, blobs, sid, "unsupported_audio")
    assert tools.probed == []


async def test_video_track_unsupported_audio(settings, repo, blobs):
    tools = StubTools(probe=ProbeResult(duration_s=60.0, audio_streams=1, video_streams=1))
    _, sid = await run_validate(settings, repo, blobs, MAGIC["m4a"], tools, ct="audio/mp4")
    assert_failed(repo, blobs, sid, "unsupported_audio")


async def test_no_audio_stream_audio_unreadable(settings, repo, blobs):
    tools = StubTools(probe=ProbeResult(duration_s=60.0, audio_streams=0, video_streams=0))
    _, sid = await run_validate(settings, repo, blobs, MAGIC["wav"], tools)
    assert_failed(repo, blobs, sid, "audio_unreadable")


async def test_ffprobe_failure_audio_unreadable(settings, repo, blobs):
    _, sid = await run_validate(settings, repo, blobs, MAGIC["wav"], StubTools(probe_error=True))
    assert_failed(repo, blobs, sid, "audio_unreadable")


@pytest.mark.parametrize(
    ("seconds", "ok"), [(0.99, False), (1.0, True), (20 * 60.0, True), (20 * 60 + 0.5, False)]
)
async def test_duration_bounds(settings, repo, blobs, seconds, ok):
    tools = StubTools(probe=ProbeResult(duration_s=seconds, audio_streams=1))
    _, sid = await run_validate(settings, repo, blobs, MAGIC["wav"], tools)
    if ok:
        assert sessions_docs.get_session(repo, "alice", sid).state == "transcribing"
    else:
        code = "audio_unreadable" if seconds < 1 else "audio_too_long"
        assert_failed(repo, blobs, sid, code)


@pytest.fixture
def long_audio_ok(monkeypatch):
    """Raise the provider's audio ceiling above the coded limit so only the coded check can fail."""
    from onolys_api.pipeline.presets import PresetResolver

    monkeypatch.setattr(PresetResolver, "max_audio_s", lambda self, provider, model: 3600.0)


@pytest.mark.usefixtures("long_audio_ok")
async def test_a_whole_recording_over_25_minutes_fails_before_transcoding(settings, repo, blobs):
    tools = StubTools(probe=ProbeResult(duration_s=25 * 60 + 1.0, audio_streams=1))
    app, sid = await run_validate(settings, repo, blobs, MAGIC["wav"], tools)
    assert_failed(repo, blobs, sid, "session_too_long")  # discarded like audio_too_long
    assert tools.transcoded == []  # before any work, and so before transcription
    assert f"{sid}-transcribe" not in app.state.queue.seen


@pytest.mark.usefixtures("long_audio_ok")
async def test_a_recording_of_exactly_25_minutes_passes(settings, repo, blobs):
    tools = StubTools(probe=ProbeResult(duration_s=25 * 60.0, audio_streams=1))
    _, sid = await run_validate(settings, repo, blobs, MAGIC["wav"], tools)
    assert sessions_docs.get_session(repo, "alice", sid).state == "transcribing"


@pytest.mark.usefixtures("long_audio_ok")
async def test_a_long_recording_with_a_narrow_time_span_passes(settings, repo, blobs):
    tools = StubTools(probe=ProbeResult(duration_s=40 * 60.0, audio_streams=1))
    body = {"coded_span": {"start_ms": 60_000, "end_ms": 660_000}}
    _, sid = await run_validate(settings, repo, blobs, MAGIC["wav"], tools, session=body)
    assert sessions_docs.get_session(repo, "alice", sid).state == "transcribing"


async def test_a_time_span_starting_beyond_the_recording_fails_before_transcoding(
    settings, repo, blobs
):
    tools = StubTools(probe=ProbeResult(duration_s=600.0, audio_streams=1))
    body = {"coded_span": {"start_ms": 900_000, "end_ms": 960_000}}
    _, sid = await run_validate(settings, repo, blobs, MAGIC["wav"], tools, session=body)
    assert_failed(repo, blobs, sid, "invalid_coded_span")
    assert tools.transcoded == []


async def test_a_turn_span_is_not_checked_against_the_recording(settings, repo, blobs):
    tools = StubTools(probe=OK)
    body = {"coded_span": {"start_turn": 0, "end_turn": 4000}}
    _, sid = await run_validate(settings, repo, blobs, MAGIC["wav"], tools, session=body)
    assert sessions_docs.get_session(repo, "alice", sid).state == "transcribing"


async def test_short_recording_warning_only(settings, repo, blobs):
    tools = StubTools(probe=ProbeResult(duration_s=9 * 60.0, audio_streams=1))
    _, sid = await run_validate(settings, repo, blobs, MAGIC["wav"], tools)
    s = sessions_docs.get_session(repo, "alice", sid)
    assert s.state == "transcribing" and s.warnings == ["short_recording"]


async def test_ten_minutes_is_not_short(settings, repo, blobs):
    tools = StubTools(probe=ProbeResult(duration_s=600.0, audio_streams=1))
    _, sid = await run_validate(settings, repo, blobs, MAGIC["wav"], tools)
    assert sessions_docs.get_session(repo, "alice", sid).warnings == []


async def test_transcode_failure_audio_unreadable_and_objects_removed(settings, repo, blobs):
    _, sid = await run_validate(
        settings, repo, blobs, MAGIC["wav"], StubTools(probe=OK, transcode_error=True)
    )
    assert_failed(repo, blobs, sid, "audio_unreadable")


async def test_unknown_duration_is_bounded_then_measured_on_the_flac(settings, repo, blobs):
    """MediaRecorder WebM has no duration header: transcode with a cap, then probe the FLAC."""
    tools = StubTools(
        probe=ProbeResult(duration_s=None, audio_streams=1),
        flac_probe=ProbeResult(duration_s=300.0, audio_streams=1),
    )
    _, sid = await run_validate(settings, repo, blobs, MAGIC["webm"], tools, ct="audio/webm")
    s = sessions_docs.get_session(repo, "alice", sid)
    assert s.warnings == ["short_recording"] and s.state == "transcribing"
    assert tools.transcoded[0][1] is not None and tools.transcoded[0][1] > 20 * 60
    assert sessions_docs.list_recordings(repo, "alice", sid)[0].duration_ms == 300_000


async def test_unknown_duration_too_long_after_cap(settings, repo, blobs):
    tools = StubTools(
        probe=ProbeResult(duration_s=None, audio_streams=1),
        flac_probe=ProbeResult(duration_s=20 * 60 + 5.0, audio_streams=1),
    )
    _, sid = await run_validate(settings, repo, blobs, MAGIC["webm"], tools, ct="audio/webm")
    assert_failed(repo, blobs, sid, "audio_too_long")


async def test_redelivery_after_move_resumes_from_original(settings, repo, blobs):
    """A retry finds the staged object gone but the original in place: no failure."""
    app, sid = await run_validate(settings, repo, blobs, MAGIC["wav"], StubTools(probe=OK))
    # simulate a crash before the step was marked done: reset step + state, drop the canonical
    sessions_docs.update_session(repo, "alice", sid, {"steps.validate.status": "pending", "state": "validating"})
    blobs.delete(f"alice/{sid}/audio/canonical.flac")
    from onolys_api.external.cloud_tasks.queue import TaskPayload

    res = app.state.runner.handle(TaskPayload(kind="validate", uid="alice", sid=sid))
    assert res.status_code == 200
    assert blobs.exists(f"alice/{sid}/audio/canonical.flac")
    assert blobs.exists(f"alice/{sid}/audio/original.wav")


async def test_late_put_after_validation_is_ignored_and_swept(settings, repo, blobs):
    """A PUT landing after the audio was validated (signed URL still live) must neither
    replace the validated original on a redelivery nor survive the step."""
    app, sid = await run_validate(settings, repo, blobs, MAGIC["wav"], StubTools(probe=OK))
    upload_id = sessions_docs.get_session(repo, "alice", sid).upload.upload_id
    blobs.put_bytes(f"uploads/alice/{sid}/{upload_id}", b"not audio at all")  # late PUT
    sessions_docs.update_session(repo, "alice", sid, {"steps.validate.status": "pending", "state": "validating"})
    from onolys_api.external.cloud_tasks.queue import TaskPayload

    res = app.state.runner.handle(TaskPayload(kind="validate", uid="alice", sid=sid))
    assert res.status_code == 200
    assert sessions_docs.get_session(repo, "alice", sid).state != "failed"
    assert blobs.get_bytes(f"alice/{sid}/audio/original.wav") == MAGIC["wav"]
    assert blobs.list_keys(f"uploads/alice/{sid}/") == []


async def test_missing_object_audio_unreadable(settings, repo, blobs):
    app, sid = await run_validate(settings, repo, blobs, MAGIC["wav"], StubTools(probe=OK))
    # a second session whose staged object vanished before validate ran
    import httpx

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        sid2 = (await c.post("/v1/sessions", json={}, headers=alice_headers())).json()["session"]["id"]
        up = (
            await c.post(
                f"/v1/sessions/{sid2}/audio",
                json={"content_type": "audio/wav", "size_bytes": 5},
                headers=alice_headers(),
            )
        ).json()
        blobs.put_bytes(f"uploads/alice/{sid2}/{up['upload_id']}", MAGIC["wav"])
        await submit_goal(c, sid2, alice_headers())
        await c.post(f"/v1/sessions/{sid2}/audio/complete", headers=alice_headers())
        blobs.delete(f"uploads/alice/{sid2}/{up['upload_id']}")
    app.state.queue.drain()
    assert_failed(repo, blobs, sid2, "audio_unreadable")


async def test_limit_comes_from_the_provider_config(settings, repo, blobs, tmp_path, monkeypatch):
    """`max_audio_s` on the STT provider entry is the one limit: a chunking provider can raise it."""
    (tmp_path / "env").mkdir(exist_ok=True)
    (tmp_path / "env" / "routes.yaml").write_text(
        "presets:\n  default: {routes: {}}\n", encoding="utf-8"
    )
    (tmp_path / "stt_providers.yaml").write_text(
        "providers:\n  p:\n    provider: google\n    model: chirp_3\n    max_audio_s: 1500\n"
        "default: p\nby_language: {}\n",
        encoding="utf-8",
    )
    s2 = settings.model_copy(update={'routes_file': str(tmp_path / "env" / "routes.yaml")})
    tools = StubTools(probe=ProbeResult(duration_s=25 * 60.0, audio_streams=1))
    _, sid = await run_validate(s2, repo, blobs, MAGIC["wav"], tools)
    assert sessions_docs.get_session(repo, "alice", sid).state == "transcribing"


@pytest.mark.parametrize("gone", ["deleting", "removed"])
async def test_delete_during_validate_leaves_no_audio_blobs(settings, repo, blobs, gone):
    """DELETE lands while validate transcodes: the task must not leave canonical/original."""
    from onolys_api.sessions.deletion import delete_session_data, session_prefixes
    from onolys_api.sessions.state import advance

    def sid_of_only_session() -> str:
        (session,) = list(repo.client.collection("sessions").stream())
        return session.id

    def delete_now() -> None:
        sid = sid_of_only_session()
        if gone == "removed":
            delete_session_data(repo, blobs, "alice", sid)
        else:  # marked deleting and blobs swept, but the session doc is still there
            advance(repo, "alice", sid, to="deleting")
            for prefix in session_prefixes("alice", sid):
                blobs.delete_prefix(prefix)

    tools = DeletingTools(delete_now, probe=OK)
    _, sid = await run_validate(settings, repo, blobs, tiny_wav(), tools)
    if gone == "deleting":  # the delete finishes afterwards (doc removal)
        delete_session_data(repo, blobs, "alice", sid)
    assert [k for k in blobs.list_keys("") if f"{sid}/" in k] == []
