"""Session transactions cannot write another owner's status mirror."""

from datetime import UTC, datetime, timedelta

import pytest

from onolys_api.external.firestore.store import NotFoundError
from onolys_api.reports.docs import ReportDoc
from onolys_api.runs import docs as run_docs
from onolys_api.runs.docs import RunDoc
from onolys_api.sessions import deletion, lifecycle, publication, sweep
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.models import SessionDoc, SessionStatusDoc
from onolys_api.tasks.runner import RunAttempt
from onolys_api.usage.limits import LimitDefaults
from onolys_api.utils import constants as c
from onolys_api.utils import paths


@pytest.mark.parametrize("operation", ["transition", "speaker", "publish", "cancel", "stale", "discard"])
def test_foreign_status_mirror_is_never_overwritten(db_factory, blobs, operation):
    repo = db_factory(blobs)
    db, uid, sid = repo, "owner", "session"
    now = datetime.now(UTC)
    state = "awaiting_input" if operation == "speaker" else "running"
    sessions_docs.create_session(repo,
        uid, sid, SessionDoc(uid=uid, state=state, stage_started_at=now - timedelta(days=1)),
        SessionStatusDoc(uid=uid, state=state),
    )
    run_docs.create_run(repo, uid, sid, "run", RunDoc(uid=uid, session_id=sid, run_id="run", change_goal="goal", clinician_speaker="A", language="en", transcript_sha256="sha", status="running", attempts=1))
    mirror = db.client.document(paths.document(c.SESSION_STATUS_COLLECTION, sid))
    mirror.update({"uid": "other-owner"})
    before = mirror.get().to_dict()
    def plan(session, status):
        return {"state": "report_ready"}, {"state": "report_ready"}

    calls = {
        "transition": lambda: lifecycle.transition_session(db, uid, sid, plan),
        "speaker": lambda: lifecycle.confirm_speaker(db, uid, sid, "A", (state,)),
        "publish": lambda: publication.publish_report(
            RunAttempt(db, uid, sid, "run", 1),
            ReportDoc(version=1, run_id="run", report={"text": "x" * 600_000}),
            {}, lambda version: plan,
        ),
        "cancel": lambda: lifecycle.cancel_session(db, uid, sid, "2026-11-28", LimitDefaults(10, 5)),
        "stale": lambda: sweep.fail_stale_session(db, uid, sid, state, now, None),
        "discard": lambda: deletion.discard_failed_upload(db, uid, sid, "invalid_audio"),
    }
    with pytest.raises(NotFoundError):
        calls[operation]()
    assert mirror.get().to_dict() == before
    assert sessions_docs.get_session(repo, uid, sid).state == state
    assert blobs.list_keys(paths.session_prefix(uid, sid)) == []
