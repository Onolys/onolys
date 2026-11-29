"""Document fixtures and builders shared by storage and lifecycle tests."""


import uuid
from datetime import UTC, datetime

import pytest
from onolys_engine import Transcript, TranscriptTurn

from onolys_api.data import docs as data_docs
from onolys_api.data.local_blobs import LocalBlobStore
from onolys_api.data.models import (
    RatingDoc,
    RatingDraftDoc,
    RecordingDoc,
    ReportDoc,
    RunDoc,
    SessionDoc,
    SessionStatusDoc,
    StepRecord,
)


@pytest.fixture
def blobs(tmp_path):
    return LocalBlobStore(tmp_path / "blobs", bucket="test-bucket")


@pytest.fixture
def repo(blobs, *, db_factory):
    return db_factory(blobs)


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
    data_docs.create_session(repo, uid, sid, s, st)
    return uid, sid


def transcript(n=3, text="hello"):
    return Transcript(
        turns=[TranscriptTurn(id=f"t{i}", speaker="A" if i % 2 else "B", text=text) for i in range(n)],
        language="en",
        duration_ms=1000,
    )


def _child_writes(repo, uid, sid):
    """Every create-style child write, as (name, callable)."""
    now = datetime.now(UTC)
    return {
        "recording": lambda: data_docs.add_recording(repo, uid, sid, "r1", RecordingDoc(gcs_uri="gs://b/x")),
        "transcript": lambda: data_docs.put_transcript(repo, uid, sid, "tr1", transcript()),
        "rating": lambda: data_docs.put_rating_revision(repo, uid, sid, "rt1", RatingDoc(card={}, created_at=now)),
        "draft": lambda: data_docs.put_rating_draft(repo, uid, sid, RatingDraftDoc(card={}, updated_at=now)),
        "run": lambda: data_docs.create_run(repo, uid, sid, "run1", RunDoc(change_goal="", clinician_speaker="S1", language="en", transcript_sha256="test-hash", uid=uid, session_id=sid, run_id="run1")),
        "report": lambda: data_docs.put_report(repo, uid, sid, "rp1", ReportDoc(version=1, run_id="run1", report={}, created_at=now)),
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
    data_docs.create_session(repo, uid, sid, s, st)
    return uid, sid
