"""Session state atomicity. Deterministic: events between the
read and the commit exercise the real Firestore transaction."""

import threading
import uuid
from datetime import UTC, datetime

import pytest

from onolys_api.external.firestore.store import NotFoundError
from onolys_api.external.gcs.local import LocalBlobStore
from onolys_api.rating.docs import RatingDraftDoc
from onolys_api.sessions import creation as sessions_creation
from onolys_api.sessions import deletion as sessions_deletion
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions import lifecycle as sessions_lifecycle
from onolys_api.sessions import state as m
from onolys_api.sessions.models import SessionDoc, SessionStatusDoc
from onolys_api.usage import limits as caps
from onolys_api.usage.limits import LimitDefaults
from onolys_api.utils.errors import ApiError
from onolys_api.voice import docs as interview_docs
from onolys_api.voice.docs import InterviewDoc

pytestmark = pytest.mark.unit
UID, SID = "u1", "s1"
D = LimitDefaults(eval_day=10, interview_day=5)


@pytest.fixture
def repo(tmp_path, *, db_factory):
    return db_factory(LocalBlobStore(tmp_path / "b"))


def make(repo, state="running", sid=SID, **fields):
    sessions_docs.create_session(repo,
        UID, sid, SessionDoc(uid=UID, state=state, **fields),
        SessionStatusDoc(uid=UID, state=state, progress=45),
    )  # fmt: skip
    return sid


# ---- advance is one transaction ----


def test_advance_does_not_overwrite_a_cancel_that_lands_after_its_check(repo, monkeypatch):
    make(repo)
    checked, outcome, result = threading.Event(), {}, {}
    real_check = m.check_transition

    def check_then_let_the_cancel_race(current, to):
        real_check(current, to)
        checked.set()  # the check passed on `running`: now a cancel tries to get in
        threading.Event().wait(0.05)  # inside the transaction the cancel must wait for us

    monkeypatch.setattr(m, "check_transition", check_then_let_the_cancel_race)

    def cancel():
        assert checked.wait(5)
        outcome["cancel"] = sessions_lifecycle.cancel_session(repo, UID, SID, caps.utc_date(), D)

    t = threading.Thread(target=cancel)
    t.start()
    try:
        m.advance(repo, UID, SID, to="report_ready", step=None)
        result["advance"] = "ok"
    except ApiError as e:
        result["advance"] = e.status
    t.join(5)
    state = sessions_docs.get_session(repo, UID, SID).state
    if outcome["cancel"][0] == "cancelled":  # the cancel won: nothing may overwrite it
        assert state == "cancelled" and result["advance"] == 409
    else:  # the advance won: the cancel must have been refused
        assert state == "report_ready" and result["advance"] == "ok"
    assert sessions_docs.get_status(repo, UID, SID).state == state


@pytest.mark.parametrize("state", ["cancelled", "deleting"])
def test_a_change_without_a_state_move_is_refused_on_a_terminal_session(repo, state):
    make(repo, state=state)
    with pytest.raises((ApiError, NotFoundError)):
        m.advance(repo, UID, SID, step="run")
    assert sessions_docs.get_session(repo, UID, SID).step is None


def test_marking_deleting_twice_is_a_noop(repo):
    make(repo)
    m.advance(repo, UID, SID, to="deleting")
    m.advance(repo, UID, SID, to="deleting")
    assert sessions_docs.get_session(repo, UID, SID).state == "deleting"


def test_delete_mark_after_cancel_is_allowed(repo):
    make(repo)
    sessions_lifecycle.cancel_session(repo, UID, SID, caps.utc_date(), D)
    m.advance(repo, UID, SID, to="deleting")
    assert sessions_docs.get_status(repo, UID, SID).state == "deleting"


# ---- discard unlinks the interview ----


def test_discard_unlinks_the_interview_so_it_can_link_again(repo):
    now = datetime.now(UTC)
    iid = uuid.uuid4().hex
    interview_docs.create_interview(repo,
        UID, iid,
        InterviewDoc(uid=UID, scenario_id="s", voice="v", state="uploaded", reservation_date="d",
                     session_id=SID, ended_at=now),
    )  # fmt: skip
    make(repo, state="validating", interview_id=iid)
    sessions_deletion.discard_failed_upload(repo, UID, SID, "audio_too_long")
    iv = interview_docs.get_interview(repo, UID, iid)
    assert (iv.state, iv.session_id) == ("ended", None)
    out = sessions_creation.create_session_for_interview(repo,
        UID, iid, "s2", SessionDoc(uid=UID, interview_id=iid), SessionStatusDoc(uid=UID),
        RatingDraftDoc(card={}, updated_at=now),
    )  # fmt: skip
    assert out == "linked"


# ---- check + write are one transaction ----


def test_a_second_transcript_put_loses_the_created_check(repo):
    make(repo, state="created")
    plan = m.transition_plan(to="awaiting_input", step=None, only_from=("created",))
    sessions_lifecycle.transition_session(repo, UID, SID, plan, children=(("transcripts/current", {"n": 1}, False),))
    with pytest.raises(ApiError) as e:
        sessions_lifecycle.transition_session(repo,
            UID, SID, plan, children=(("transcripts/current", {"n": 2}, False),)
        )
    assert e.value.status == 409
    assert repo.client.document(f"sessions/{SID}/transcripts/current").get().to_dict() == {"n": 1}


def test_large_transcript_loser_removes_only_its_unique_attachment(repo, monkeypatch):
    from onolys_engine import Transcript, TranscriptTurn

    from onolys_api.sessions.inputs import store_transcript
    from onolys_api.sessions.state import transition_plan

    make(repo, state="created")
    session = sessions_docs.get_session(repo, UID, SID)
    winner = Transcript(turns=[TranscriptTurn(id="t1", speaker="A", text="winner" * 100_000)])
    loser = Transcript(turns=[TranscriptTurn(id="t1", speaker="A", text="loser!" * 100_000)])
    transition = sessions_lifecycle.transition_session

    def winner_commits_first(db, *args, **kwargs):
        monkeypatch.setattr(sessions_lifecycle, "transition_session", transition)
        store_transcript(repo, repo.blobs, UID, SID, session, winner, None, transition_plan=transition_plan, transition_session=sessions_lifecycle.transition_session)
        return transition(db, *args, **kwargs)

    monkeypatch.setattr(sessions_lifecycle, "transition_session", winner_commits_first)
    with pytest.raises(ApiError) as error:
        store_transcript(repo, repo.blobs, UID, SID, session, loser, None, transition_plan=transition_plan, transition_session=sessions_lifecycle.transition_session)
    assert error.value.status == 409
    stored = sessions_docs.get_transcript(repo, UID, SID, "current", resolve=False)
    assert stored.pointer is not None
    assert stored.pointer.key.startswith(f"{UID}/{SID}/transcripts/")
    assert stored.pointer.key.endswith(".json")
    assert repo.blobs.list_keys("") == [stored.pointer.key]
    assert sessions_docs.get_transcript(repo, UID, SID, "current").transcript == winner
