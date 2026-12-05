"""A run starts atomically: the state check, the cap reservation, the run creation,
`first_run_id` and the move to `running` are one repo transaction (`start_run`), so two
concurrent retries cannot both win.

Runs against the isolated local Firestore emulator.
"""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from helpers.auth import emulator_token
from starlette.testclient import TestClient

from onolys_api.pipeline.start import maybe_start_first_run
from onolys_api.runs import docs as run_docs
from onolys_api.sessions import docs as sessions_docs
from onolys_api.usage.charge import release_run_slot
from pipeline.test_first_run import (
    RecordingQueue,
    make_client,
    mk_settings,
    new_session,
    rate,
    repo,  # noqa: F401  (fixture)
    set_flags,
    user_counters,
)

pytestmark = pytest.mark.unit
READY = {"transcript_ready": True, "speaker_confirmed": True, "clinician_speaker": "S1"}


def _post(app, h, sid, barrier):
    with TestClient(app) as c:
        barrier.wait()
        return c.post(f"/v1/sessions/{sid}/retry", json={}, headers=h)


def _fail_run_step(repo_, uid, sid):
    """A transient failure of the run step: the only thing `POST /retry` re-enters as a run."""
    sessions_docs.update_session(repo_, uid, sid, {"error": {"code": "upstream_unavailable", "step": "run", "kind": "transient"}})


def test_two_concurrent_retries_exactly_one_wins(repo):  # noqa: F811
    queue = RecordingQueue()
    app = make_client(repo, mk_settings(max_active_runs=2), queue)
    uid = f"u{uuid.uuid4().hex[:10]}"
    h = {"Authorization": "Bearer " + emulator_token(uid)}
    sid = new_session(repo, uid, state="failed", ready=True, **READY)
    _fail_run_step(repo, uid, sid)
    barrier = threading.Barrier(2)
    with ThreadPoolExecutor(2) as ex:
        rs = [f.result() for f in [ex.submit(_post, app, h, sid, barrier) for _ in range(2)]]
    assert sorted(r.status_code for r in rs) == [202, 409], [r.text for r in rs]
    loser = next(r for r in rs if r.status_code == 409)
    assert loser.json()["details"][0]["code"] == "invalid_state"
    assert len(run_docs.list_runs(repo, uid, sid)) == 1
    assert len(queue.runs) == 1
    assert sessions_docs.get_session(repo, uid, sid).state == "running"
    assert user_counters(repo, uid) == (1, 1)  # the loser holds no slot; a retry charges once


def _post_retry(app, uid, sid):
    with TestClient(app) as c:
        return c.post(f"/v1/sessions/{sid}/retry", headers={"Authorization": "Bearer " + emulator_token(uid)})


def _linked_ready(repo, uid, **fields):  # noqa: F811
    sid = new_session(repo, uid, state="awaiting_input", ready=True, **READY, **fields)
    set_flags(repo, uid, sid, rating_submitted=True)
    return sid


# ---- a rating is final once its report is ready; only a system failure may retry


def test_try_again_after_a_system_failure_reuses_the_stored_rating(repo):  # noqa: F811
    uid = f"u{uuid.uuid4().hex[:10]}"
    sid = new_session(repo, uid, state="awaiting_input", ready=True)
    rid = rate(repo, uid, sid)
    set_flags(repo, uid, sid, **READY)
    sessions_docs.update_session(
        repo, uid, sid, {
            "state": "failed",
            "error": {"code": "upstream_unavailable", "step": "run", "kind": "transient"},
        },
    )
    r = _post_retry(make_client(repo, mk_settings(), RecordingQueue()), uid, sid)
    assert r.status_code == 202, r.text
    assert run_docs.get_run(repo, uid, sid, r.json()["run_id"]).rating_id == rid


def test_session_detail_exposes_interview_id(repo):  # noqa: F811
    uid = f"u{uuid.uuid4().hex[:10]}"
    linked = _linked_ready(repo, uid, interview_id="iv1")
    plain = _linked_ready(repo, uid)
    h = {"Authorization": "Bearer " + emulator_token(uid)}
    with TestClient(make_client(repo)) as c:
        assert c.get(f"/v1/sessions/{linked}", headers=h).json()["interview_id"] == "iv1"
        assert c.get(f"/v1/sessions/{plain}", headers=h).json()["interview_id"] is None


# ---- a run costs n_runs units ---------------------------------------------------


def test_auto_first_run_takes_one_slot_for_n_runs(repo):  # noqa: F811
    uid = f"u{uuid.uuid4().hex[:10]}"
    sid = _linked_ready(repo, uid, n_runs=2)
    maybe_start_first_run(repo, RecordingQueue(), uid, sid, mk_settings())
    assert user_counters(repo, uid) == (1, 0)


# ---- Try again after a failed FREE interview run stays free -------------------------


def _fail_system(repo_, uid, sid, run_id):

    run_docs.update_run(repo_, uid, sid, run_id, {"status": "failed", "error": "upstream_unavailable"})
    release_run_slot(repo_, uid, sid, run_id)  # refund: free run, nothing given
    sessions_docs.update_session(repo_,
        uid, sid, {"state": "failed", "error": {"code": "upstream_unavailable", "step": "run", "kind": "transient"}}
    )


def test_session_detail_exposes_free_run(repo):  # noqa: F811
    uid = f"u{uuid.uuid4().hex[:10]}"
    free = _linked_ready(repo, uid, interview_id="iv1")
    plain = _linked_ready(repo, uid)
    h = {"Authorization": "Bearer " + emulator_token(uid)}
    with TestClient(make_client(repo)) as c:
        got = [c.get(f"/v1/sessions/{s}", headers=h).json()["free_run"] for s in (free, plain)]
    assert got == [True, False]
