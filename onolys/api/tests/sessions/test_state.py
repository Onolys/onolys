"""Job state machine core: transitions, progress table, status mirror."""

import typing

import pytest
from onolys_engine import Stage as EngineStage

from onolys_api.external.gcs.local import LocalBlobStore
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions import state as m
from onolys_api.sessions import state as progress
from onolys_api.sessions.models import SessionDoc, SessionError, SessionStatusDoc
from onolys_api.utils import constants as c
from onolys_api.utils.errors import ApiError

UID, SID = "u1", "s1"


@pytest.fixture
def repo(tmp_path, *, db_factory):
    r = db_factory(LocalBlobStore(tmp_path / "b"))
    sessions_docs.create_session(r, UID, SID, SessionDoc(uid=UID), SessionStatusDoc(uid=UID))
    return r


def walk(repo, *states):
    for s in states:
        m.advance(repo, UID, SID, to=s, error=SessionError(code="x") if s == "failed" else None)


def test_states_match_the_prd_enum():
    assert set(c.STATES) == {
        "created", "uploading", "validating", "transcribing", "awaiting_input",
        "queued", "running", "report_ready", "failed", "deleting", "upload_incomplete",
        "cancelled",
    }  # fmt: skip
    assert set(m.TRANSITIONS) == set(c.STATES)


def test_happy_path_and_progress_table(repo):
    seen = []
    for s in ("uploading", "validating", "transcribing", "awaiting_input", "running"):
        m.advance(repo, UID, SID, to=s)
        seen.append(sessions_docs.get_status(repo, UID, SID).progress)
    assert seen == [5, 10, 20, 40, 45]
    m.advance(repo, UID, SID, to="report_ready")
    st = sessions_docs.get_status(repo, UID, SID)
    assert (st.state, st.progress) == ("report_ready", 100)
    assert sessions_docs.get_session(repo, UID, SID).state == "report_ready"


@pytest.mark.parametrize(
    "start,to",
    [
        ("created", "running"),
        ("created", "validating"),
        ("uploading", "transcribing"),
        ("validating", "awaiting_input"),
        ("transcribing", "running"),
        ("awaiting_input", "report_ready"),
        ("running", "awaiting_input"),
        ("report_ready", "uploading"),
        ("report_ready", "report_ready"),
    ],
)
def test_illegal_transitions_are_409_invalid_state(repo, start, to):
    sessions_docs.update_session(repo, UID, SID, {"state": start})
    with pytest.raises(ApiError) as e:
        m.advance(repo, UID, SID, to=to)
    assert e.value.status == 409 and e.value.details[0]["code"] == "invalid_state"
    assert sessions_docs.get_session(repo, UID, SID).state == start


def test_deleting_is_terminal_and_reachable_from_everywhere(repo):
    for s in c.STATES:
        if s != "deleting":
            assert "deleting" in m.TRANSITIONS[s]
    assert m.TRANSITIONS["deleting"] == frozenset()


def test_rerun_goes_from_report_ready_or_failed_and_restarts_at_45(repo):
    walk(repo, "uploading", "validating", "transcribing", "awaiting_input", "running")
    walk(repo, "report_ready")
    m.advance(repo, UID, SID, to="running")
    assert sessions_docs.get_status(repo, UID, SID).progress == 45
    m.advance(repo, UID, SID, to="failed", error=SessionError(code="x"))
    m.advance(repo, UID, SID, to="running")
    assert sessions_docs.get_status(repo, UID, SID).progress == 45


def test_failed_keeps_last_progress_and_needs_an_error(repo):
    walk(repo, "uploading", "validating")
    with pytest.raises(ValueError):
        m.advance(repo, UID, SID, to="failed")
    m.advance(
        repo, UID, SID, to="failed", error=SessionError(code="audio_unreadable", step="validate")
    )
    st = sessions_docs.get_status(repo, UID, SID)
    assert (st.state, st.progress, st.error_code) == ("failed", 10, "audio_unreadable")
    assert sessions_docs.get_session(repo, UID, SID).error == SessionError(
        code="audio_unreadable", step="validate", counted=False
    )


def test_error_is_cleared_when_leaving_failed(repo):
    walk(repo, "uploading", "validating", "failed", "running")
    assert sessions_docs.get_status(repo, UID, SID).error_code is None
    assert sessions_docs.get_session(repo, UID, SID).error is None


def test_stage_weights_keys_match_engine_stages():
    assert set(progress.STAGE_WEIGHTS) == set(typing.get_args(EngineStage))


def test_stage_weights_sum_and_never_decrease_in_any_order(repo):
    assert (
        progress.STAGE_WEIGHTS == {"code": 40, "tips": 8, "assemble": 3} and progress.RUN_START_PROGRESS + 51 < 99
    )
    walk(repo, "uploading", "validating", "transcribing", "awaiting_input", "running")
    order = ["code", "tips", "assemble"]
    last = sessions_docs.get_status(repo, UID, SID).progress
    for stage in order:
        m.advance(repo, UID, SID, step=stage)  # started: label only
        assert sessions_docs.get_status(repo, UID, SID).progress == last
        m.advance(repo, UID, SID, step=stage, stage_done=stage)
        p = sessions_docs.get_status(repo, UID, SID).progress
        assert p > last
        last = p
    assert last == 96  # under the 99 cap; 100 only on report_ready
    m.advance(repo, UID, SID, to="report_ready")
    assert sessions_docs.get_status(repo, UID, SID).progress == 100


def test_progress_never_decreases_on_repeated_or_lower_updates(repo):
    walk(repo, "uploading", "validating", "transcribing", "awaiting_input")
    before = sessions_docs.get_status(repo, UID, SID).progress
    m.advance(repo, UID, SID, flags={"transcript_ready": True})
    assert sessions_docs.get_status(repo, UID, SID).progress == before
    assert m.next_progress(50, "uploading") == 50  # table value 5 < current


def test_flags_and_error_code_mirror_to_status_doc(repo):
    walk(repo, "uploading", "validating", "transcribing", "awaiting_input")
    m.advance(repo, UID, SID, flags={"transcript_ready": True, "speaker_confirmed": True})
    m.advance(repo, UID, SID, error=SessionError(code="monthly_cap_reached"))
    st, s = sessions_docs.get_status(repo, UID, SID), sessions_docs.get_session(repo, UID, SID)
    assert st.transcript_ready and st.speaker_confirmed and not st.rating_submitted
    assert s.transcript_ready and s.speaker_confirmed
    assert st.state == "awaiting_input" and st.error_code == "monthly_cap_reached"
    with pytest.raises(ValueError):
        m.advance(repo, UID, SID, flags={"bogus": True})


def test_report_version_mirrors_to_both_docs(repo):
    walk(repo, "uploading", "validating", "transcribing", "awaiting_input", "running")
    m.advance(repo, UID, SID, to="report_ready", latest_report_version=1)
    assert sessions_docs.get_status(repo, UID, SID).latest_report_version == 1
    assert sessions_docs.get_session(repo, UID, SID).latest_report_version == 1


def test_every_transition_mirrors_status(repo):
    for state in ("uploading", "validating"):
        m.advance(repo, UID, SID, to=state)
        assert sessions_docs.get_status(repo, UID, SID).state == sessions_docs.get_session(repo, UID, SID).state == state


def test_queued_transitions_progress_and_next_state():
    assert m.TRANSITIONS["queued"] == frozenset({"running", "cancelled", "deleting"})
    assert "queued" in m.TRANSITIONS["awaiting_input"] and "queued" in m.TRANSITIONS["failed"]
    assert "queued" in c.CANCELLABLE_STATES
    assert c.STATE_PROGRESS["queued"] == 40 and c.NEXT_STATE["queued"] == "running"
    assert "queued" not in c.FAILURES and "queued" not in c.STALE_STATES
    assert "queued" in c._NOT_DELETING
