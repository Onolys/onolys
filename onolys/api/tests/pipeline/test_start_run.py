"""The first run starts atomically: the state check, the run creation, `first_run_id` and the
move to `running` are one repo transaction (`reservations.start_run`), so two concurrent starts
cannot both win. There is no manual start.

Runs against the isolated local Firestore emulator.
"""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from helpers.auth import emulator_token
from starlette.testclient import TestClient

from onolys_api.pipeline.reservations import StartOutcome, start_run
from onolys_api.runs import docs as run_docs
from onolys_api.sessions import docs as sessions_docs
from pipeline.test_first_run import (
    make_client,
    new_session,
    repo,  # noqa: F401  (fixture)
    set_flags,
    units_used,
)

pytestmark = pytest.mark.unit
READY = {"transcript_ready": True, "clinician_speaker": "S1"}


def test_two_concurrent_first_starts_exactly_one_wins(repo):  # noqa: F811
    uid = f"u{uuid.uuid4().hex[:10]}"
    sid = new_session(repo, uid, state="detecting", ready=True, **READY)
    set_flags(repo, uid, sid, rating_submitted=True, change_goal="g")
    barrier = threading.Barrier(2)

    def go():
        barrier.wait()
        return start_run(repo, uid, sid, uuid.uuid4().hex, "sha", 45, clinician="S1")

    with ThreadPoolExecutor(2) as ex:
        outcomes = [f.result() for f in [ex.submit(go) for _ in range(2)]]
    assert set(outcomes) == {StartOutcome.STARTED, StartOutcome.ALREADY}
    (run,) = run_docs.list_runs(repo, uid, sid)
    sess = sessions_docs.get_session(repo, uid, sid)
    assert (sess.state, sess.first_run_id) == ("running", run.run_id)
    assert units_used(repo, uid) == 0


def _linked_ready(repo, uid, **fields):  # noqa: F811
    sid = new_session(repo, uid, state="detecting", ready=True, **READY, **fields)
    set_flags(repo, uid, sid, rating_submitted=True, change_goal="g")
    return sid


def test_session_detail_exposes_interview_id(repo):  # noqa: F811
    uid = f"u{uuid.uuid4().hex[:10]}"
    linked = _linked_ready(repo, uid, interview_id="iv1")
    plain = _linked_ready(repo, uid)
    h = {"Authorization": "Bearer " + emulator_token(uid)}
    with TestClient(make_client(repo)) as c:
        assert c.get(f"/v1/sessions/{linked}", headers=h).json()["interview_id"] == "iv1"
        assert c.get(f"/v1/sessions/{plain}", headers=h).json()["interview_id"] is None


def test_auto_first_run_charges_nothing_for_n_runs(repo):  # noqa: F811
    uid = f"u{uuid.uuid4().hex[:10]}"
    sid = _linked_ready(repo, uid, n_runs=2)
    assert start_run(repo, uid, sid, "run", "sha", 45, clinician="S1") is StartOutcome.STARTED
    assert units_used(repo, uid) == 0


def test_session_detail_exposes_free_run(repo):  # noqa: F811
    uid = f"u{uuid.uuid4().hex[:10]}"
    free = _linked_ready(repo, uid, interview_id="iv1")
    plain = _linked_ready(repo, uid)
    h = {"Authorization": "Bearer " + emulator_token(uid)}
    with TestClient(make_client(repo)) as c:
        got = [c.get(f"/v1/sessions/{s}", headers=h).json()["free_run"] for s in (free, plain)]
    assert got == [True, False]
