"""Bounded sweep pages progress past retained tombstones."""

from datetime import UTC, datetime, timedelta

import pytest

from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.models import SessionDoc, SessionStatusDoc
from onolys_api.sessions.sweep import run_sweep

NOW = datetime(2026, 1, 3, tzinfo=UTC)
OLD = NOW - timedelta(days=1)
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
