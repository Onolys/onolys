"""Bounded sweep pages progress past retained tombstones and legitimate active users."""

from datetime import UTC, datetime, timedelta

import pytest

from onolys_api.runs import docs as run_docs
from onolys_api.runs.docs import RunDoc
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions import sweep as sessions_sweep
from onolys_api.sessions.models import SessionDoc, SessionStatusDoc
from onolys_api.sessions.sweep import run_sweep
from onolys_api.usage import charge as usage_charge
from onolys_api.usage import docs as usage_docs
from onolys_api.usage.limits import LimitDefaults

NOW = datetime(2026, 1, 3, tzinfo=UTC)
OLD = NOW - timedelta(days=1)
DATE = "2026-01-03"
pytestmark = pytest.mark.unit


@pytest.fixture
def pair(blobs, *, db_factory):
    return db_factory(blobs), db_factory(blobs, separate_client=True)


def session(repo, uid, sid, state, *, at=NOW, discard_code=None):
    sessions_docs.create_session(repo,
        uid, sid, SessionDoc(uid=uid, state=state, stage_started_at=at, updated_at=at,
                            created_at=at, discard_code=discard_code),
        SessionStatusDoc(uid=uid, state=state, updated_at=at),
    )


def reserve(repo, settings, uid):
    assert usage_charge.reserve_usage(repo, uid, "eval", DATE, LimitDefaults.from_settings(settings), 100) == "ok"


def test_discard_tombstone_page_does_not_starve_ordinary_deletes(pair, settings, blobs):
    first, second = pair
    for i in range(2):
        session(first, "owner", f"discard{i}", "deleting", at=OLD,
                discard_code="audio_unreadable")
    session(first, "owner", "ordinary", "deleting", at=OLD + timedelta(seconds=1))
    assert run_sweep(first, blobs, settings, NOW, batch=2).deleted == 0
    assert run_sweep(second, blobs, settings, NOW, batch=2).deleted == 1
    for i in range(2):
        assert sessions_docs.get_session(first, "owner", f"discard{i}").discard_code == "audio_unreadable"


def test_active_users_cannot_starve_later_leaked_user_across_instances(pair, settings, blobs):
    first, second = pair
    for uid in ("a-live", "b-live", "z-leak"):
        reserve(first, settings, uid)
        session(first, uid, uid, "running" if uid != "z-leak" else "failed")
        run_docs.create_run(first,
            uid,
            uid,
            "run",
            RunDoc(
                change_goal="",
                clinician_speaker="S1",
                language="en",
                transcript_sha256="test-hash",
                uid=uid,
                session_id=uid,
                run_id="run",
                status="running" if uid != "z-leak" else "failed",
                cap_date=DATE,
            ),
        )
    assert run_sweep(first, blobs, settings, NOW, batch=1).repaired == 0
    assert run_sweep(second, blobs, settings, NOW, batch=1).repaired == 0
    assert run_sweep(first, blobs, settings, NOW, batch=1).repaired == 1
    assert usage_docs.get_user(first, "z-leak").active_runs == 0
    assert usage_docs.get_user(first, "a-live").active_runs == 1
    assert usage_docs.get_user(first, "b-live").active_runs == 1


def test_active_scan_wraps_and_keeps_tied_candidates_after_cursor_leaves(pair, settings):
    first, second = pair
    for uid in ("a", "b", "c"):
        reserve(first, settings, uid)
    assert sessions_sweep.list_uids_with_active_runs(first, 1) == ["a"]
    first.client.collection("users").document("a").set({"active_runs": 0}, merge=True)
    assert sessions_sweep.list_uids_with_active_runs(second, 1) == ["b"]
    assert sessions_sweep.list_uids_with_active_runs(first, 1) == ["c"]
    assert sessions_sweep.list_uids_with_active_runs(second, 1) == ["b"]
    assert sessions_sweep.list_uids_with_active_runs(first, 0) == []


@pytest.mark.parametrize("checkpoint", [{}, {"active_runs": True, "uid": "a"},
                                        {"active_runs": 1, "uid": "invalid/path"}])
def test_missing_or_invalid_checkpoint_restarts_scan(pair, settings, checkpoint):
    from onolys_api.utils.paths import active_scan

    first, second = pair
    reserve(first, settings, "a")
    first.client.document(active_scan()).set(checkpoint)
    assert sessions_sweep.list_uids_with_active_runs(second, 1) == ["a"]


def test_active_scan_ignores_unrelated_account_metadata(pair, settings):
    from onolys_api.sessions.sweep import list_uids_with_active_runs
    from onolys_api.utils.constants import USERS_COLLECTION
    from onolys_api.utils.paths import document

    first, second = pair
    reserve(first, settings, "a")
    first.client.document(document(USERS_COLLECTION, "a")).set({"created_at": "bad"}, merge=True)
    assert list_uids_with_active_runs(second, 1) == ["a"]
