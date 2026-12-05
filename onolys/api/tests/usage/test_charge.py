"""Run slot release: `release_run_slot` gives back only the `active_runs` slot, once, and
never touches usage (refunds live on the session `charge`).

Db-level tests run against the isolated local Firestore emulator.
"""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from pipeline.test_first_run import (
    RecordingQueue,
    mk_settings,
    new_session,
    repo,  # noqa: F401  (fixture)
    set_flags,
    user_counters,
)

from onolys_api.external.firestore.store import NotFoundError
from onolys_api.pipeline.start import maybe_start_first_run
from onolys_api.runs import docs as run_docs
from onolys_api.usage.charge import release_run_slot

pytestmark = pytest.mark.unit
READY = {"transcript_ready": True, "speaker_confirmed": True, "clinician_speaker": "S1"}


def _start(repo, uid, **fields):  # noqa: F811
    sid = new_session(repo, uid, state="awaiting_input", ready=True, **READY, **fields)
    set_flags(repo, uid, sid, rating_submitted=True)
    maybe_start_first_run(repo, RecordingQueue(), uid, sid, mk_settings(max_active_runs=3))
    (run,) = run_docs.list_runs(repo, uid, sid)
    return sid, run


def test_start_takes_a_slot_and_no_usage(repo):  # noqa: F811
    uid = "us" + uuid.uuid4().hex[:6]
    _start(repo, uid)
    assert user_counters(repo, uid) == (1, 0)


def test_release_gives_back_the_slot_once_and_no_usage(repo):  # noqa: F811
    uid = "uc" + uuid.uuid4().hex[:6]
    sid, run = _start(repo, uid)
    assert release_run_slot(repo, uid, sid, run.run_id) is True
    assert run_docs.get_run(repo, uid, sid, run.run_id).released is True
    assert user_counters(repo, uid) == (0, 0)
    assert release_run_slot(repo, uid, sid, run.run_id) is False  # second call: nothing changes
    assert user_counters(repo, uid) == (0, 0)


def test_concurrent_release_frees_one_slot_once(repo):  # noqa: F811
    uid = "ud" + uuid.uuid4().hex[:6]
    sid, run = _start(repo, uid)
    _start(repo, uid)
    assert user_counters(repo, uid) == (2, 0)
    barrier = threading.Barrier(2)

    def release(_):
        barrier.wait(timeout=30)
        return release_run_slot(repo, uid, sid, run.run_id)

    with ThreadPoolExecutor(2) as pool:
        got = sorted(pool.map(release, range(2)))
    assert got == [False, True]
    assert user_counters(repo, uid) == (1, 0)


def test_release_of_a_vanished_run_raises_not_found(repo):  # noqa: F811
    uid = "uv" + uuid.uuid4().hex[:6]
    sid, _ = _start(repo, uid)
    with pytest.raises(NotFoundError):
        release_run_slot(repo, uid, sid, "nope")
