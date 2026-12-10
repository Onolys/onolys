"""Recovery: stale settlement + run failure in ONE transaction, transient stale
failures, the server-side sweep and unique delete-task names. Real emulator, controlled clock, no sleeps."""

from datetime import UTC, datetime, timedelta

import pytest
from helpers.auth import emulator_token
from helpers.firestore import session_paths

from onolys_api.app import create_app
from onolys_api.external.cloud_tasks.queue import TaskPayload
from onolys_api.runs import docs as run_docs
from onolys_api.runs.docs import RunDoc
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.models import SessionDoc, SessionStatusDoc, StepRecord
from onolys_api.sessions.sweep import run_sweep, settle_if_stale
from onolys_api.tasks.handlers import task_name
from onolys_api.utils import paths

pytestmark = pytest.mark.unit
T0 = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
LATE = T0 + timedelta(days=2)
UID = "alice"
def alice_headers():
    return {"Authorization": "Bearer " + emulator_token(UID)}


def sid_of(n: int) -> str:
    return f"{n:032x}"


@pytest.fixture
def repo(blobs, *, db_factory):
    return db_factory(blobs)


def seed(repo, settings, n=1, state="running", run_status="running", at=T0, **extra):
    """A session in `state` since `at`; for `running` also its run."""
    sid = sid_of(n)
    run_id = f"run{n}" if run_status else None
    steps = {"transcribe": StepRecord(status="pending", stt_limit_s=60.0)}
    sessions_docs.create_session(repo,
        UID, sid,
        SessionDoc(uid=UID, state=state, step="transcribe", steps=steps, created_at=at,
                   updated_at=at, stage_started_at=at, first_run_id=run_id, **extra),
        SessionStatusDoc(uid=UID, state=state, progress=50, updated_at=at),
    )  # fmt: skip
    if run_id is not None:
        run_docs.create_run(repo,
            UID, sid, run_id,
            RunDoc(change_goal="", clinician_speaker="S1", language="en", transcript_sha256="test-hash", uid=UID, session_id=sid, run_id=run_id, status=run_status),
        )  # fmt: skip
    return sid


# ---- the stale fail also fails the session's run in the same transaction ----


def test_stale_fail_fails_the_run_with_the_session(repo, settings):
    sid = seed(repo, settings)
    settle_if_stale(repo, sessions_docs.get_session(repo, UID, sid), LATE, settings)
    assert sessions_docs.get_session(repo, UID, sid).state == "failed"
    run = run_docs.get_run(repo, UID, sid, "run1")
    assert (run.status, run.error) == ("failed", "run_failed")


# ---- a stale failure is a lost task: transient, retryable, honest copy ----


@pytest.mark.parametrize("state,step", [("transcribing", "transcribe"), ("validating", "validate"),
                                        ("running", "run")])  # fmt: skip
def test_stale_failures_are_transient(repo, settings, state, step):
    sid = seed(repo, settings, state=state, run_status="running" if state == "running" else None)
    settle_if_stale(repo, sessions_docs.get_session(repo, UID, sid), LATE, settings)
    s, st = sessions_docs.get_session(repo, UID, sid), sessions_docs.get_status(repo, UID, sid)
    assert s.state == "failed" and s.error.step == step
    assert (s.error.code, s.error.kind) == ("deadline_exceeded", "transient")
    assert st.error_kind == "transient"


# ---- the sweep ----


def test_sweep_settles_stale_sessions_and_resumes_deletes(repo, settings, blobs):
    stale = seed(repo, settings, n=1)  # running, stale
    fresh = seed(repo, settings, n=2, at=LATE - timedelta(seconds=10))  # not stale yet
    gone = seed(repo, settings, n=4, state="deleting", run_status=None)
    young = seed(repo, settings, n=5, state="deleting", run_status=None,
                 at=LATE - timedelta(seconds=10))  # fmt: skip
    blobs.put_bytes(f"{UID}/{gone}/audio.wav", b"x", "audio/wav")

    out = run_sweep(repo, blobs, settings, LATE)

    assert sessions_docs.get_session(repo, UID, stale).state == "failed"
    assert sessions_docs.get_session(repo, UID, fresh).state == "running"
    assert run_docs.get_run(repo, UID, stale, "run1").status == "failed"
    assert run_docs.get_run(repo, UID, fresh, "run2").status == "running"
    with pytest.raises(Exception, match="not found"):
        sessions_docs.get_session(repo, UID, gone)
    assert not blobs.list_keys(f"{UID}/{gone}/")
    assert sessions_docs.get_session(repo, UID, young).state == "deleting"  # inside the grace window
    assert (out.settled, out.deleted) == (1, 1)

    again = run_sweep(repo, blobs, settings, LATE)  # idempotent
    assert (again.settled, again.deleted) == (0, 0)


def test_legacy_waiting_sessions_are_readable_and_swept_without_deletion(repo, settings, blobs):
    sid = seed(repo, settings, state="detecting", run_status=None)
    repo.client.document(paths.session(sid)).update({"state": "awaiting_input"})
    status = repo.client.document(paths.document("session_status", sid))
    status.update({"state": "awaiting_input", "waited_ms": 60_000})
    assert sessions_docs.get_session(repo, UID, sid).state == "detecting"
    assert sessions_docs.get_status(repo, UID, sid).state == "detecting"

    assert run_sweep(repo, blobs, settings, LATE).settled == 1
    session = sessions_docs.get_session(repo, UID, sid)
    assert (session.state, session.error.code, session.error.step) == (
        "failed", "deadline_exceeded", "detect-clinician",
    )
    assert status.get().to_dict()["state"] == "failed"


def test_sweep_batch_is_bounded(repo, settings, blobs):
    for n in range(1, 6):
        seed(repo, settings, n=n, state="deleting", run_status=None)
    assert run_sweep(repo, blobs, settings, LATE, batch=2).deleted == 2
    assert run_sweep(repo, blobs, settings, LATE, batch=2).deleted == 2
    assert run_sweep(repo, blobs, settings, LATE, batch=2).deleted == 1


def test_sweep_leaves_a_failed_upload_tombstone_alone(repo, settings, blobs):
    sid = seed(repo, settings, state="deleting", run_status=None, discard_code="audio_unreadable")
    assert run_sweep(repo, blobs, settings, LATE).deleted == 0
    assert sessions_docs.get_session(repo, UID, sid).state == "deleting"


async def test_sweep_endpoint(settings, blobs, repo, client_for):
    app, client = client_for
    sid = seed(repo, settings, state="deleting", run_status=None)
    app.state.clock = lambda: LATE
    r = await client.post("/tasks/sweep")
    assert r.status_code == 200 and r.json()["deleted"] == 1
    assert (await client.post("/tasks/sweep")).json() == {"settled": 0, "deleted": 0}
    assert session_paths(repo, sid) == []  # nothing of it is left


@pytest.fixture
async def client_for(settings, blobs, repo):
    import httpx

    app = create_app(settings, db=repo, blobs=blobs)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    ) as c:
        yield app, c


# ---- a repeated DELETE is not deduped by Cloud Tasks ----


def test_delete_task_names_are_unique_per_enqueue():
    first = TaskPayload(kind="delete", uid=UID, sid=sid_of(1))
    again = TaskPayload(kind="delete", uid=UID, sid=sid_of(1), n=1_767_268_800)
    assert task_name(first) != task_name(again)
    assert task_name(first) == f"{sid_of(1)}-delete"  # an old in-flight task keeps its name


async def test_a_second_failed_delete_enqueues_a_new_task(settings, blobs, repo, client_for):
    app, client = client_for
    sid = seed(repo, settings, state="created", run_status=None)
    blobs.delete_prefix = lambda p: (_ for _ in ()).throw(RuntimeError("gcs down"))
    app.state.clock = lambda: T0
    assert (await client.delete(f"/v1/sessions/{sid}", headers=alice_headers())).status_code == 503
    app.state.clock = lambda: T0 + timedelta(minutes=20)
    assert (await client.delete(f"/v1/sessions/{sid}", headers=alice_headers())).status_code == 503
    assert len({task_name(p) for p in app.state.queue.pending}) == 2
