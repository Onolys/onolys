"""Cross-instance atomicity: several Db instances (one firestore.Client each) race on
the same docs, like multiple Cloud Run instances. Firestore transactions keep the outcome
correct. Needs the emulator."""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest

from onolys_api.external.gcs.local import LocalBlobStore
from onolys_api.reports import docs as report_docs
from onolys_api.reports.docs import ReportDoc
from onolys_api.runs import docs as run_docs
from onolys_api.runs.docs import RunDoc
from onolys_api.sessions import deletion as sessions_deletion
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions import lifecycle as sessions_lifecycle
from onolys_api.sessions import publication as sessions_publication
from onolys_api.sessions import sweep as sessions_sweep
from onolys_api.sessions.models import SessionDoc, SessionStatusDoc
from onolys_api.tasks import runner as tasks_runner
from onolys_api.usage import charge as usage_charge
from onolys_api.usage import docs as usage_docs
from onolys_api.usage import limits as caps
from onolys_api.utils.config import Settings
from onolys_api.utils.errors import ApiError
from onolys_api.voice import docs as interview_docs
from onolys_api.voice.docs import InterviewDoc

pytestmark = pytest.mark.integration

NOON = datetime(2026, 11, 20, 12, 0, tzinfo=UTC)
LEASE = 540.0


@pytest.fixture
def repos(tmp_path, db_factory):
    """Three independent repo instances, each with its own client."""
    blobs = LocalBlobStore(tmp_path / "blobs", bucket="test-bucket")
    return [
        db_factory(blobs, separate_client=True)
        for _ in range(3)
    ]


def test_cross_instance_concurrent_claims_one_wins(repos):
    uid, sid = f"u-{uuid.uuid4().hex[:10]}", f"s-{uuid.uuid4().hex[:10]}"
    now = datetime.now(UTC)
    sessions_docs.create_session(repos[0],
        uid, sid, SessionDoc(uid=uid, created_at=now, updated_at=now),
        SessionStatusDoc(uid=uid, updated_at=now),
    )  # fmt: skip
    for r in repos:  # warm each client's gRPC channel so the race is on the claim itself
        sessions_docs.get_session(r, uid, sid)
    barrier = threading.Barrier(len(repos))

    def claim(r):
        barrier.wait(timeout=30)
        return tasks_runner.claim_step(r, uid, sid, "validate", now, LEASE).outcome

    with ThreadPoolExecutor(len(repos)) as ex:
        outs = list(ex.map(claim, repos))
    assert outs.count("claimed") == 1 and outs.count("busy") == len(repos) - 1


def test_cross_instance_concurrent_reservations_never_exceed_the_cap(repos):
    u = f"u-{uuid.uuid4().hex[:10]}"
    s = Settings(env="test", session_cap_day=1, max_active_runs=1000)

    for r in repos:  # warm each client's gRPC channel
        usage_docs.get_usage(r, u, "2026-11-20")
    barrier = threading.Barrier(len(repos))

    def attempt(repo):
        barrier.wait(timeout=30)
        try:
            caps.reserve(repo, s, u, "eval", NOON)
            return "ok"
        except ApiError as e:
            return e.details[0]["code"]

    with ThreadPoolExecutor(len(repos)) as ex:
        outs = list(ex.map(attempt, repos))
    assert outs.count("ok") == 1 and outs.count("daily_cap_reached") == len(repos) - 1
    assert usage_docs.get_usage(repos[0], u, "2026-11-20").runs == 1


def _running_session(repo, uid, sid):
    now = datetime.now(UTC)
    sessions_docs.create_session(repo,
        uid, sid, SessionDoc(uid=uid, state="running", created_at=now, updated_at=now),
        SessionStatusDoc(uid=uid, state="running", progress=45, updated_at=now),
    )  # fmt: skip


def test_transition_session_cannot_overwrite_a_cancel_from_another_instance(repos):
    """The plan runs on the state read inside the transaction."""
    from onolys_api.sessions.state import transition_plan
    from onolys_api.usage.limits import LimitDefaults

    uid, sid = f"u-{uuid.uuid4().hex[:10]}", f"s-{uuid.uuid4().hex[:10]}"
    _running_session(repos[0], uid, sid)
    assert sessions_lifecycle.cancel_session(repos[1], uid, sid, caps.utc_date(), LimitDefaults(10, 5))[0] == (
        "cancelled"
    )
    with pytest.raises(ApiError) as e:
        sessions_lifecycle.transition_session(repos[0], uid, sid, transition_plan(to="report_ready", step=None))
    assert e.value.status == 409
    assert sessions_docs.get_session(repos[2], uid, sid).state == "cancelled"


def test_publish_report_after_a_cancel_from_another_instance_stores_nothing(repos):
    """The report is published only while the session is still `running`."""
    from onolys_api.sessions.state import transition_plan
    from onolys_api.tasks.errors import Cancelled
    from onolys_api.tasks.runner import RunAttempt
    from onolys_api.usage.limits import LimitDefaults

    uid, sid = f"u-{uuid.uuid4().hex[:10]}", f"s-{uuid.uuid4().hex[:10]}"
    _running_session(repos[0], uid, sid)
    run_docs.create_run(repos[0],
        uid,
        sid,
        "r1",
        RunDoc(
            change_goal="",
            clinician_speaker="S1",
            language="en",
            transcript_sha256="test-hash",
            uid=uid,
            session_id=sid,
            run_id="r1",
            status="running",
            attempts=1,
        ),
    )
    sessions_lifecycle.cancel_session(repos[1], uid, sid, caps.utc_date(), LimitDefaults(10, 5))
    with pytest.raises(Cancelled):
        sessions_publication.publish_report(
            RunAttempt(repos[0], uid, sid, "r1", 1),
            ReportDoc(version=0, run_id="r1", report={"k": 1}),
            {"stage": None},
            lambda v: transition_plan(to="report_ready", latest_report_version=v),
        )
    assert report_docs.list_reports(repos[2], uid, sid) == []


def test_discard_failed_upload_unlinks_the_interview(repos):
    """The tombstone and the interview reset commit in one transaction."""

    uid, sid = f"u-{uuid.uuid4().hex[:10]}", f"s-{uuid.uuid4().hex[:10]}"
    iid = f"i-{uuid.uuid4().hex[:10]}"
    interview_docs.create_interview(repos[0],
        uid, iid,
        InterviewDoc(uid=uid, scenario_id="s", voice="v", state="uploaded", reservation_date="d",
                     session_id=sid),
    )  # fmt: skip
    now = datetime.now(UTC)
    sessions_docs.create_session(repos[0],
        uid, sid, SessionDoc(uid=uid, state="validating", interview_id=iid),
        SessionStatusDoc(uid=uid, updated_at=now),
    )  # fmt: skip
    sessions_deletion.discard_failed_upload(repos[1], uid, sid, "audio_too_long")
    iv = interview_docs.get_interview(repos[2], uid, iid)
    assert (iv.state, iv.session_id) == ("ended", None)
    with pytest.raises(Exception):  # noqa: B017  (NotFoundError: the session is gone)
        sessions_docs.get_session(repos[2], uid, sid)


def test_stale_fail_releases_runs_in_one_txn_and_reconcile_repairs_a_leak(repos):
    """`fail_stale_session(release_runs=True)` writes the failure and the slot releases of
    every unreleased run (two here: no two-writes-to-one-doc trouble) in ONE transaction;
    `reconcile_active_runs` lowers `active_runs` to the runs that really hold a slot."""
    from datetime import timedelta

    from onolys_api.sessions.models import SessionError
    from onolys_api.usage.limits import LimitDefaults

    uid, sid = f"u-{uuid.uuid4().hex[:10]}", f"s-{uuid.uuid4().hex[:10]}"
    day = caps.utc_date()
    _running_session(repos[0], uid, sid)
    defaults = LimitDefaults(10, 5)
    for rid in ("r1", "r2"):
        assert usage_charge.reserve_usage(repos[0], uid, "eval", day, defaults, 9) == "ok"
        run_docs.create_run(repos[0],
            uid, sid, rid, RunDoc(change_goal="", clinician_speaker="S1", language="en", transcript_sha256="test-hash", uid=uid, session_id=sid, run_id=rid, status="running",
                                  cap_date=day),
        )  # fmt: skip
    err = SessionError(code="deadline_exceeded", step="run", kind="transient")
    future = datetime.now(UTC) + timedelta(days=1)
    assert sessions_sweep.fail_stale_session(repos[1], uid, sid, "running", future, err, release_runs=True)
    assert sessions_docs.get_session(repos[2], uid, sid).state == "failed"
    assert usage_docs.get_user(repos[2], uid).active_runs == 0
    for rid in ("r1", "r2"):
        run = run_docs.get_run(repos[2], uid, sid, rid)
        assert (run.status, run.released, run.error) == ("failed", True, "run_failed")
    assert usage_docs.get_usage(repos[2], uid, day).runs == 0  # a crash refunds the units

    # a leak: the counter claims a slot no run holds any more
    usage_charge.reserve_usage(repos[0], uid, "eval", day, defaults, 9)
    assert usage_docs.get_user(repos[0], uid).active_runs == 1
    assert sessions_sweep.reconcile_active_runs(repos[1], uid) == 1
    assert usage_docs.get_user(repos[2], uid).active_runs == 0
    assert sessions_sweep.reconcile_active_runs(repos[1], uid) == 0  # idempotent
    assert uid not in sessions_sweep.list_uids_with_active_runs(repos[2], 500)
    assert sid not in [s.id for s in sessions_sweep.list_sessions_stuck(repos[2], "running", future, 500)]


def test_concurrent_put_idempotency_same_key_one_wins_and_never_raises(repos):
    """Same-key session creates race on one idempotency doc. Firestore answers the extra writers
    with Aborted (lock contention); that must read as "lost the race" (False), never escape as
    an exception (the API turned it into a 500)."""
    from onolys_api.sessions.models import IdempotencyDoc

    uid, key = f"u-{uuid.uuid4().hex[:10]}", "race-key"
    doc = IdempotencyDoc(body_hash="h", response={}, created_at=datetime.now(UTC))
    n = len(repos)  # One writer per independent client, racing on the same document.
    barrier = threading.Barrier(n)

    def put(i):
        barrier.wait(timeout=30)
        return sessions_docs.put_idempotency(repos[i % len(repos)], uid, key, doc)

    with ThreadPoolExecutor(n) as ex:
        outs = list(ex.map(put, range(n)))
    assert outs.count(True) == 1 and outs.count(False) == n - 1
