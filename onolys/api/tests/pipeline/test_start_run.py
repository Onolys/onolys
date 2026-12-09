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

from onolys_api.pipeline.start import maybe_start_first_run
from onolys_api.runs import docs as run_docs
from onolys_api.sessions import docs as sessions_docs
from pipeline.test_first_run import (
    RecordingQueue,
    make_client,
    mk_settings,
    new_session,
    rate,
    repo,  # noqa: F401  (fixture)
    set_flags,
    units_used,
)

pytestmark = pytest.mark.unit
READY = {"transcript_ready": True, "speaker_confirmed": True, "clinician_speaker": "S1"}


def test_two_concurrent_first_starts_exactly_one_wins(repo):  # noqa: F811
    s, queue = mk_settings(), RecordingQueue()
    uid = f"u{uuid.uuid4().hex[:10]}"
    sid = new_session(repo, uid, state="awaiting_input", ready=True, **READY)
    set_flags(repo, uid, sid, rating_submitted=True)
    barrier = threading.Barrier(2)

    def go():
        barrier.wait()
        maybe_start_first_run(repo, queue, uid, sid, s)

    with ThreadPoolExecutor(2) as ex:
        for f in [ex.submit(go) for _ in range(2)]:
            f.result()
    (run,) = run_docs.list_runs(repo, uid, sid)
    assert len(queue.runs) == 1
    sess = sessions_docs.get_session(repo, uid, sid)
    assert (sess.state, sess.first_run_id) == ("running", run.run_id)
    assert units_used(repo, uid) == 0


def test_first_run_starts_once_when_the_last_input_lands_concurrently(repo):  # noqa: F811
    s = mk_settings()
    for _ in range(3):
        queue = RecordingQueue()
        uid = f"u{uuid.uuid4().hex[:10]}"
        sid = new_session(repo, uid, state="awaiting_input", ready=True)
        rate(repo, uid, sid)
        set_flags(repo, uid, sid, **READY)
        barrier = threading.Barrier(2)

        def auto(sid=sid, uid=uid, queue=queue, barrier=barrier):
            barrier.wait()
            maybe_start_first_run(repo, queue, uid, sid, s)

        with ThreadPoolExecutor(2) as ex:
            for f in [ex.submit(auto), ex.submit(auto)]:
                f.result()
        assert len(run_docs.list_runs(repo, uid, sid)) == 1
        assert len(queue.runs) == 1
        sess = sessions_docs.get_session(repo, uid, sid)
        assert sess.first_run_id == run_docs.list_runs(repo, uid, sid)[0].run_id


def test_no_post_route_starts_a_run(repo):  # noqa: F811
    uid = f"u{uuid.uuid4().hex[:10]}"
    sid = _linked_ready(repo, uid)
    queue = RecordingQueue()
    with TestClient(make_client(repo, mk_settings(), queue)) as c:
        r = c.post(f"/v1/sessions/{sid}/runs", json={},
                   headers={"Authorization": "Bearer " + emulator_token(uid)})  # fmt: skip
    assert r.status_code == 405
    assert run_docs.list_runs(repo, uid, sid) == [] and queue.runs == []


def _linked_ready(repo, uid, **fields):  # noqa: F811
    sid = new_session(repo, uid, state="awaiting_input", ready=True, **READY, **fields)
    set_flags(repo, uid, sid, rating_submitted=True)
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
    maybe_start_first_run(repo, RecordingQueue(), uid, sid, mk_settings())
    assert units_used(repo, uid) == 0


def test_session_detail_exposes_free_run(repo):  # noqa: F811
    uid = f"u{uuid.uuid4().hex[:10]}"
    free = _linked_ready(repo, uid, interview_id="iv1")
    plain = _linked_ready(repo, uid)
    h = {"Authorization": "Bearer " + emulator_token(uid)}
    with TestClient(make_client(repo)) as c:
        got = [c.get(f"/v1/sessions/{s}", headers=h).json()["free_run"] for s in (free, plain)]
    assert got == [True, False]
