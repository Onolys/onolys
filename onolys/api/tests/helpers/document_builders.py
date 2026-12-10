"""Document fixtures and builders shared by storage and lifecycle tests."""


import uuid
from datetime import UTC, datetime

import pytest
from onolys_engine import Transcript, TranscriptTurn

from onolys_api.external.firestore.store import NotFoundError
from onolys_api.external.gcs import blobs as blob_data
from onolys_api.external.gcs.local import LocalBlobStore
from onolys_api.rating import docs as rating_docs
from onolys_api.rating.cards import save_rating
from onolys_api.rating.docs import RatingDraftDoc
from onolys_api.reports.docs import ReportDoc
from onolys_api.runs import docs as run_docs
from onolys_api.runs.docs import RunDoc
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.models import RecordingDoc, SessionDoc, SessionStatusDoc, StepRecord
from onolys_api.sessions.publication import publish_report
from onolys_api.sessions.state import transition_plan
from onolys_api.tasks.runner import RunAttempt
from onolys_api.utils import paths
from onolys_api.utils.constants import TRANSCRIPTS_COLLECTION


@pytest.fixture
def blobs(tmp_path):
    return LocalBlobStore(tmp_path / "blobs", bucket="test-bucket")


@pytest.fixture
def repo(blobs, *, db_factory):
    return db_factory(blobs)


def store_transcript(db, uid, sid, tid, transcript):
    session = sessions_docs.get_session(db, uid, sid)
    doc = sessions_docs.prepare_transcript(db, uid, sid, transcript, session.language)
    ref = db.client.document(paths.child(sid, TRANSCRIPTS_COLLECTION, tid))
    try:
        sessions_docs.create_child(db, uid, sid, ref, doc.to_store(), exclusive=False)
    except NotFoundError:
        blob_data.drop(db.blobs, doc.pointer)
        raise


def new_ids():
    return f"u-{uuid.uuid4().hex[:10]}", f"s-{uuid.uuid4().hex[:10]}"


def mk_session(uid, title="t", created_at=None):
    now = created_at or datetime.now(UTC)
    return (
        SessionDoc(uid=uid, title=title, created_at=now, updated_at=now),
        SessionStatusDoc(uid=uid, updated_at=now),
    )


def seed(repo, uid=None, sid=None, **kw):
    uid, sid = uid or new_ids()[0], sid or new_ids()[1]
    s, st = mk_session(uid, **kw)
    sessions_docs.create_session(repo, uid, sid, s, st)
    return uid, sid


def transcript(n=3, text="hello"):
    return Transcript(
        turns=[TranscriptTurn(id=f"t{i}", speaker="A" if i % 2 else "B", text=text) for i in range(n)],
        language="en",
        duration_ms=1000,
    )


def create_running_run(repo, uid, sid, run_id):
    sessions_docs.update_session(
        repo, uid, sid, {"state": "running", "first_run_id": run_id}, status={"state": "running"}
    )
    run_docs.create_run(
        repo, uid, sid, run_id,
        RunDoc(
            change_goal="g", clinician_speaker="S1", language="en",
            transcript_sha256="test-hash", uid=uid, session_id=sid, run_id=run_id,
            status="running", attempts=1,
        ),
    )


def publish_fixture_report(repo, uid, sid, run_id, payload):
    return publish_report(
        RunAttempt(repo, uid, sid, run_id, 1),
        ReportDoc(version=0, run_id=run_id, report=payload),
        {},
        lambda version: transition_plan(to="report_ready", step=None, latest_report_version=version),
    )


def _child_writes(repo, uid, sid):
    """Every create-style child write, as (name, callable)."""
    now = datetime.now(UTC)
    return {
        "recording": lambda: sessions_docs.add_recording(repo, uid, sid, "r1", RecordingDoc(gcs_uri="gs://b/x")),
        "transcript": lambda: store_transcript(repo, uid, sid, "tr1", transcript()),
        "rating": lambda: save_rating(repo, uid, sid, {"change_goal": "g"}, final=True),
        "draft": lambda: rating_docs.put_rating_draft(repo, uid, sid, RatingDraftDoc(card={}, updated_at=now)),
        "run": lambda: run_docs.create_run(repo, uid, sid, "run1", RunDoc(change_goal="", clinician_speaker="S1", language="en", transcript_sha256="test-hash", uid=uid, session_id=sid, run_id="run1")),
        "report": lambda: publish_fixture_report(repo, uid, sid, "run1", {}),
    }  # fmt: skip


CHILD_WRITES = ["recording", "transcript", "rating", "draft", "run", "report"]


class DeleteOnPut(LocalBlobStore):
    """Runs `hook` on the next blob write: the DELETE lands between a repo call's start and
    its Firestore write (the big-payload path writes the blob first)."""

    hook = None

    def put_bytes(self, key, data, content_type="application/octet-stream"):
        hook, self.hook = self.hook, None
        super().put_bytes(key, data, content_type)
        if hook:
            hook()


T_OLD = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def seed_state(repo, state, updated_at, step="transcribe"):
    uid, sid = new_ids()
    s = SessionDoc(
        uid=uid, state=state, step=step, created_at=updated_at, updated_at=updated_at,
        steps={step: StepRecord(status="pending")},
    )  # fmt: skip
    st = SessionStatusDoc(uid=uid, state=state, step=step, progress=20, updated_at=updated_at)
    sessions_docs.create_session(repo, uid, sid, s, st)
    return uid, sid
