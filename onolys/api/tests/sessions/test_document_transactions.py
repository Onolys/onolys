"""Document transactions."""


from datetime import UTC, datetime, timedelta

import pytest
from helpers import document_builders
from helpers.document_builders import T_OLD, seed, seed_state
from helpers.firestore import session_paths

from onolys_api.external.firestore.store import NotFoundError
from onolys_api.runs import docs as run_docs
from onolys_api.runs.docs import RunDoc
from onolys_api.sessions import deletion as sessions_deletion
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions import lifecycle as sessions_lifecycle
from onolys_api.sessions import sweep as sessions_sweep
from onolys_api.sessions.models import RecordingDoc, SessionError

blobs = document_builders.blobs

repo = document_builders.repo


def test_fail_stale_session_marks_failed_and_mirrors_status(repo):
    cutoff = T_OLD + timedelta(minutes=30)
    uid, sid = seed_state(repo, "transcribing", T_OLD)
    err = SessionError(code="transcription_failed", step="transcribe")
    assert sessions_sweep.fail_stale_session(repo, uid, sid, "transcribing", cutoff, err) is True
    s, st = sessions_docs.get_session(repo, uid, sid), sessions_docs.get_status(repo, uid, sid)
    assert (s.state, s.error.code, s.error.step) == ("failed", "transcription_failed", "transcribe")
    assert s.steps["transcribe"].status == "failed"
    assert s.steps["transcribe"].error == "transcription_failed"
    assert s.steps["transcribe"].ended is not None
    assert (st.state, st.error_code, st.progress) == ("failed", "transcription_failed", 20)
    # idempotent: the second call finds it failed
    assert sessions_sweep.fail_stale_session(repo, uid, sid, "transcribing", cutoff, err) is False


def test_fail_stale_session_to_upload_incomplete_has_no_error(repo):
    uid, sid = seed_state(repo, "uploading", T_OLD, step="upload")
    cutoff = T_OLD + timedelta(minutes=30)
    assert sessions_sweep.fail_stale_session(repo, uid, sid, "uploading", cutoff, None, to="upload_incomplete")
    s, st = sessions_docs.get_session(repo, uid, sid), sessions_docs.get_status(repo, uid, sid)
    assert (s.state, s.error, st.state, st.error_code) == ("upload_incomplete", None,
                                                          "upload_incomplete", None)  # fmt: skip


def test_fail_stale_session_skips_fresh_moved_on_and_foreign(repo):
    cutoff = T_OLD + timedelta(minutes=30)
    err = SessionError(code="transcription_failed", step="transcribe")
    fresh = seed_state(repo, "transcribing", cutoff + timedelta(seconds=1))
    assert sessions_sweep.fail_stale_session(repo, *fresh, "transcribing", cutoff, err) is False
    assert sessions_docs.get_session(repo, *fresh).state == "transcribing"
    done = seed_state(repo, "awaiting_input", T_OLD)  # a poll finished it meanwhile
    assert sessions_sweep.fail_stale_session(repo, *done, "transcribing", cutoff, err) is False
    assert sessions_docs.get_session(repo, *done).state == "awaiting_input"
    uid, sid = seed_state(repo, "transcribing", T_OLD)
    with pytest.raises(NotFoundError):
        sessions_sweep.fail_stale_session(repo, "someone-else", sid, "transcribing", cutoff, err)
    assert sessions_docs.get_session(repo, uid, sid).state == "transcribing"


def test_confirm_speaker_write_once_and_idempotent(repo):
    uid, sid = seed(repo)
    allowed = ("awaiting_input",)
    assert sessions_lifecycle.confirm_speaker(repo, uid, sid, "A", allowed) == "conflict"
    sessions_docs.update_session(repo, uid, sid, {"state": "awaiting_input"})
    assert sessions_lifecycle.confirm_speaker(repo, uid, sid, "A", allowed) == "written"
    assert sessions_docs.get_status(repo, uid, sid).speaker_confirmed
    for state in ("awaiting_input", "running", "report_ready"):
        sessions_docs.update_session(repo, uid, sid, {"state": state})
        before, status = sessions_docs.get_session(repo, uid, sid), sessions_docs.get_status(repo, uid, sid)
        assert sessions_lifecycle.confirm_speaker(repo, uid, sid, "A", allowed) == "same"
        assert sessions_lifecycle.confirm_speaker(repo, uid, sid, "B", allowed) == "conflict"
        assert sessions_docs.get_session(repo, uid, sid) == before
        assert sessions_docs.get_status(repo, uid, sid) == status


@pytest.mark.parametrize("state", ["failed", "cancelled", "deleting"])
@pytest.mark.parametrize("confirmed", [False, True])
def test_confirm_speaker_terminal_states_precede_idempotency(repo, state, confirmed):
    uid, sid = seed(repo)
    sessions_docs.update_session(repo,
        uid,
        sid,
        {
            "state": state,
            "speaker_confirmed": confirmed,
            "clinician_speaker": "A",
        },
    )
    before = sessions_docs.get_session(repo, uid, sid)
    for speaker in ("A", "B"):
        assert sessions_lifecycle.confirm_speaker(repo, uid, sid, speaker, ("awaiting_input",)) == "conflict"
    assert sessions_docs.get_session(repo, uid, sid) == before


def test_discard_failed_upload_leaves_only_a_data_free_stub(repo):
    uid, sid = seed(repo)
    now = datetime.now(UTC)
    sessions_docs.add_recording(repo, uid, sid, "original", RecordingDoc(gcs_uri="gs://b/x"))
    run_docs.create_run(repo,
        uid,
        sid,
        "run1",
        RunDoc(
            change_goal="",
            clinician_speaker="S1",
            language="en",
            transcript_sha256="test-hash",
            uid=uid,
            session_id=sid,
            run_id="run1",
            started=now,
        ),
    )
    sessions_deletion.discard_failed_upload(repo, uid, sid, "audio_too_long")
    with pytest.raises(NotFoundError):
        sessions_docs.get_session(repo, uid, sid)
    st = sessions_docs.get_status(repo, uid, sid)
    assert (st.state, st.error_code) == ("upload_failed", "audio_too_long")
    assert abs((st.expire_at - st.updated_at) - timedelta(days=7)) < timedelta(seconds=5)
    assert all("session_status" in p for p in session_paths(repo, sid))
    page = sessions_docs.list_sessions(repo, uid)
    assert sid not in [s.id for s in page.items]
    with pytest.raises(NotFoundError):  # a second discard has no session to act on
        sessions_deletion.discard_failed_upload(repo, uid, sid, "audio_too_long")


def test_discard_failed_upload_refuses_a_cancelled_session(repo):
    """Cancel deletes nothing; a late file-check discard must not wipe it."""
    from onolys_api.external.firestore.store import ConflictError
    from onolys_api.usage import limits as caps
    from onolys_api.usage.limits import LimitDefaults

    uid, sid = seed(repo)
    sessions_docs.add_recording(repo, uid, sid, "original", RecordingDoc(gcs_uri="gs://b/x"))
    sessions_lifecycle.cancel_session(repo, uid, sid, caps.utc_date(), LimitDefaults(eval_day=10, interview_day=5))
    with pytest.raises(ConflictError):
        sessions_deletion.discard_failed_upload(repo, uid, sid, "audio_unreadable")
    assert sessions_docs.get_session(repo, uid, sid).state == "cancelled"
    assert sessions_docs.get_status(repo, uid, sid).state == "cancelled"  # no upload_failed stub
    assert len(sessions_docs.list_recordings(repo, uid, sid)) == 1


def test_discard_failed_upload_refuses_a_foreign_session(repo):
    uid, sid = seed(repo)
    with pytest.raises(NotFoundError):
        sessions_deletion.discard_failed_upload(repo, "someone-else", sid, "audio_unreadable")
    assert sessions_docs.get_session(repo, uid, sid)
