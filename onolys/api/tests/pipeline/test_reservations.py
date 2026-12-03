"""Reservation ownership and status mirrors use the real Firestore transaction."""

# ruff: noqa: F811

import pytest

from onolys_api.external.firestore.store import NotFoundError
from onolys_api.pipeline import reservations
from onolys_api.sessions import docs as sessions_docs
from onolys_api.usage.limits import LimitDefaults
from onolys_api.utils import constants as c
from onolys_api.utils import paths
from pipeline.test_first_run import new_session, repo, user_counters  # noqa: F401

DATE = "2026-11-28"


def ready(repo, operation):
    uid = "reservation-owner"
    sid = new_session(
        repo, uid, state="failed" if operation == "retry" else "awaiting_input", ready=True,
        speaker_confirmed=True, clinician_speaker="S1", rating_submitted=True,
    )
    if operation == "retry":
        sessions_docs.update_session(repo, uid, sid, {
            "error": {"code": "upstream_unavailable", "step": "transcribe", "kind": "transient"},
        })
    return uid, sid


def reserve(repo, uid, sid, operation):
    args = (repo, uid, sid, "run", DATE, LimitDefaults(10, 5), 3, "sha", 45)
    if operation == "first":
        return reservations.start_run(*args, reservations.FIRST_RUN)
    if operation == "manual":
        return reservations.start_run(*args, reservations.StartPolicy())
    return reservations.retry_step(repo, uid, sid, "transcribe", "transcribing", 3, 30)


@pytest.mark.parametrize("operation", ["first", "manual", "retry"])
@pytest.mark.parametrize("target", ["session", "status"])
def test_foreign_owner_is_refused_before_any_reservation_or_retry(repo, operation, target):  # noqa: F811
    uid, sid = ready(repo, operation)
    path = paths.session(sid) if target == "session" else paths.document(c.SESSION_STATUS_COLLECTION, sid)
    ref = repo.client.document(path)
    ref.update({"uid": "other-owner"})
    before = ref.get().to_dict()
    with pytest.raises(NotFoundError):
        reserve(repo, uid, sid, operation)
    assert ref.get().to_dict() == before
    assert user_counters(repo, uid, DATE) == (0, 0)
    assert not list(repo.client.collection(paths.child_collection(sid, c.RUNS_COLLECTION)).stream())
    assert repo.client.document(paths.session(sid)).get().to_dict().get("retry_count", 0) == 0


@pytest.mark.parametrize("operation", ["first", "manual", "retry"])
def test_missing_status_mirror_is_recreated_when_the_operation_commits(repo, operation):  # noqa: F811
    uid, sid = ready(repo, operation)
    mirror = repo.client.document(paths.document(c.SESSION_STATUS_COLLECTION, sid))
    mirror.delete()
    assert reserve(repo, uid, sid, operation) == (True if operation == "retry" else "started")
    status = sessions_docs.get_status(repo, uid, sid)
    assert status.uid == uid
    assert status.state == ("transcribing" if operation == "retry" else "running")
    assert sessions_docs.get_session(repo, uid, sid).state == status.state
    assert user_counters(repo, uid, DATE) == ((0, 0) if operation == "retry" else (1, 1))
