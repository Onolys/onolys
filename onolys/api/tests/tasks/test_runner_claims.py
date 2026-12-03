"""Task claims preserve ownership, terminal states, and lease recovery."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from helpers import document_builders
from helpers.document_builders import new_ids, seed

from onolys_api.external.firestore.store import NotFoundError
from onolys_api.runs import docs as run_docs
from onolys_api.runs.docs import RunDoc
from onolys_api.sessions import docs as sessions_docs
from onolys_api.tasks import runner as tasks_runner
from onolys_api.tasks.errors import Superseded

blobs = document_builders.blobs



@pytest.fixture
def repo(blobs, db_factory):  # noqa: F811
    return db_factory(blobs)


# ---- step/run claim with lease ----

LEASE = 540.0


def test_claim_step_new_then_busy_then_reclaimable_after_lease(repo):
    uid, sid = seed(repo)
    t0 = datetime.now(UTC)
    c = tasks_runner.claim_step(repo, uid, sid, "validate", t0, LEASE)
    assert (c.outcome, c.attempts) == ("claimed", 1)
    rec = sessions_docs.get_session(repo, uid, sid).steps["validate"]
    assert rec.status == "running" and rec.attempts == 1 and rec.started is not None
    assert (
        tasks_runner.claim_step(repo, uid, sid, "validate", t0 + timedelta(seconds=60), LEASE).outcome == "busy"
    )
    late = tasks_runner.claim_step(repo, uid, sid, "validate", t0 + timedelta(seconds=LEASE + 1), LEASE)
    assert (late.outcome, late.attempts) == ("claimed", 2)


def test_claim_step_done_and_failed_are_terminal_and_keep_other_fields(repo):
    uid, sid = seed(repo)
    now = datetime.now(UTC)
    sessions_docs.update_session(repo, uid, sid, {"steps.transcribe.stt_operation": "op-1"})
    assert tasks_runner.claim_step(repo, uid, sid, "transcribe", now, LEASE).outcome == "claimed"
    assert sessions_docs.get_session(repo, uid, sid).steps["transcribe"].stt_operation == "op-1"
    sessions_docs.update_session(repo, uid, sid, {"steps.transcribe.status": "done"})
    assert tasks_runner.claim_step(repo, uid, sid, "transcribe", now, LEASE).outcome == "done"
    sessions_docs.update_session(repo, uid, sid, {"steps.validate.status": "failed"})
    assert tasks_runner.claim_step(repo, uid, sid, "validate", now, LEASE).outcome == "failed"


def test_claim_step_released_to_pending_is_claimable_again(repo):
    uid, sid = seed(repo)
    now = datetime.now(UTC)
    tasks_runner.claim_step(repo, uid, sid, "validate", now, LEASE)
    sessions_docs.update_session(repo, uid, sid, {"steps.validate.status": "pending"})
    c = tasks_runner.claim_step(repo, uid, sid, "validate", now, LEASE)
    assert (c.outcome, c.attempts) == ("claimed", 2)


def test_claim_run_lifecycle(repo):
    uid, sid = seed(repo)
    sessions_docs.update_session(repo, uid, sid, {"state": "running"}, status={"state": "running"})
    run_id = f"run-{uuid.uuid4().hex[:8]}"
    now = datetime.now(UTC)
    run_docs.create_run(repo,
        uid,
        sid,
        run_id,
        RunDoc(
            change_goal="",
            clinician_speaker="S1",
            language="en",
            transcript_sha256="test-hash",
            uid=uid,
            session_id=sid,
            run_id=run_id,
        ),
    )
    assert tasks_runner.claim_run(repo, uid, sid, run_id, now, LEASE).outcome == "claimed"
    r = run_docs.get_run(repo, uid, sid, run_id)
    assert r.status == "running" and r.attempts == 1 and r.started is not None
    assert tasks_runner.claim_run(repo, uid, sid, run_id, now, LEASE).outcome == "busy"
    run_docs.update_run(repo, uid, sid, run_id, {"status": "done"})
    assert tasks_runner.claim_run(repo, uid, sid, run_id, now, LEASE).outcome == "done"


def test_a_released_run_cannot_write_to_a_running_session(repo):
    from helpers.document_builders import create_running_run

    uid, sid = seed(repo)
    create_running_run(repo, uid, sid, "old")
    run_docs.update_run(repo, uid, sid, "old", {"released": True})
    create_running_run(repo, uid, sid, "current")

    with pytest.raises(Superseded):
        tasks_runner.RunAttempt(repo, uid, sid, "old", 1).update(llm_started=True)
    with pytest.raises(Superseded):
        tasks_runner.claim_run(repo, uid, sid, "old", datetime.now(UTC), LEASE)
    assert run_docs.get_run(repo, uid, sid, "old").llm_started is False

    # A free run still owns a slot until it is settled.
    tasks_runner.RunAttempt(repo, uid, sid, "current", 1).update(llm_started=True)
    current = run_docs.get_run(repo, uid, sid, "current")
    assert current.llm_started and not current.counted and not current.released


def test_claim_is_uid_scoped(repo):
    uid, sid = seed(repo)
    other = new_ids()[0]
    with pytest.raises(NotFoundError):
        tasks_runner.claim_step(repo, other, sid, "validate", datetime.now(UTC), LEASE)
    with pytest.raises(NotFoundError):
        tasks_runner.claim_run(repo, other, sid, "nope", datetime.now(UTC), LEASE)


def test_two_concurrent_claims_one_wins(repo):
    from concurrent.futures import ThreadPoolExecutor

    uid, sid = seed(repo)
    now = datetime.now(UTC)
    with ThreadPoolExecutor(4) as ex:
        outs = list(
            ex.map(lambda _: tasks_runner.claim_step(repo, uid, sid, "validate", now, LEASE).outcome, range(4))
        )
    assert outs.count("claimed") == 1 and outs.count("busy") == 3
