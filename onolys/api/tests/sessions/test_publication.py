"""Report publication: report, run, session and slot land in one transaction."""

import pytest

from onolys_api.external.firestore.store import NotFoundError
from onolys_api.external.gcs.local import LocalBlobStore
from onolys_api.reports import docs as report_docs
from onolys_api.reports.docs import ReportDoc
from onolys_api.runs import docs as run_docs
from onolys_api.runs.docs import RunDoc
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions import lifecycle as sessions_lifecycle
from onolys_api.sessions import publication as sessions_publication
from onolys_api.sessions import state as m
from onolys_api.sessions.models import SessionDoc, SessionStatusDoc
from onolys_api.tasks.errors import Cancelled, Superseded
from onolys_api.tasks.runner import RunAttempt
from onolys_api.usage import limits as caps
from onolys_api.usage.limits import LimitDefaults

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


def run_doc(repo, run_id="r1"):
    run_docs.create_run(repo,
        UID,
        SID,
        run_id,
        RunDoc(
            change_goal="",
            clinician_speaker="S1",
            language="en",
            transcript_sha256="test-hash",
            uid=UID,
            run_id=run_id,
            session_id=SID,
            cap_date="2026-11-20",
            status="running",
            attempts=1,
        ),
    )


def publish(repo, run_id="r1", report=None):
    return sessions_publication.publish_report(
        RunAttempt(repo, UID, SID, run_id, 1),
        ReportDoc(version=0, run_id=run_id, report=report or {"k": 1}),
        {"stage": None, "run_info": {"a": 1}},
        lambda v: m.transition_plan(to="report_ready", step=None, latest_report_version=v),
    )  # fmt: skip


def test_publish_is_one_unit_report_run_session_and_slot(repo):
    make(repo)
    run_doc(repo)
    doc = publish(repo)
    assert doc is not None and doc.version == 1
    assert [r.version for r in report_docs.list_reports(repo, UID, SID)] == [1]
    s, st = sessions_docs.get_session(repo, UID, SID), sessions_docs.get_status(repo, UID, SID)
    assert (s.state, s.latest_report_version, st.progress) == ("report_ready", 1, 100)
    run = run_docs.get_run(repo, UID, SID, "r1")
    assert run.released and run.run_info == {"a": 1}


def test_publish_after_a_cancel_stores_nothing(repo):
    make(repo)
    run_doc(repo)
    sessions_lifecycle.cancel_session(repo, UID, SID, caps.utc_date(), D)
    with pytest.raises(Cancelled):
        publish(repo)
    assert report_docs.list_reports(repo, UID, SID) == []
    assert sessions_docs.get_session(repo, UID, SID).state == "cancelled"


def test_publish_on_a_deleting_session_stores_nothing_and_drops_the_blob(repo):
    make(repo)
    run_doc(repo)
    m.advance(repo, UID, SID, to="deleting")
    with pytest.raises(NotFoundError):
        publish(repo, report={"big": "x" * 600_000})
    assert report_docs.list_reports(repo, UID, SID) == []
    assert repo.blobs.list_keys(f"{UID}/{SID}/") == []


def test_publish_twice_keeps_the_first_report(repo):
    make(repo)
    run_doc(repo)
    first = publish(repo, report={"k": 1})
    with pytest.raises(Superseded):
        publish(repo, report={"k": 2})
    (listed,) = report_docs.list_reports(repo, UID, SID)
    assert listed.version == first.version == 1
    assert report_docs.get_report_by_version(repo, UID, SID, listed.version).report == {"k": 1}
