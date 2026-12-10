"""`open_interview_exists`: at most one open (`created` or `live`) interview per user.

Runs against the isolated local Firestore emulator.
"""

import uuid

import pytest
from pipeline.test_first_run import repo  # noqa: F401  (fixture)

from onolys_api.external.firestore.store import in_transaction
from onolys_api.usage.slots import open_interview_exists
from onolys_api.utils import paths

pytestmark = pytest.mark.unit


def _interview(repo, uid, state):  # noqa: F811
    repo.client.document(paths.document("interviews", uuid.uuid4().hex)).set(
        {"uid": uid, "state": state, "reservation_month": "2026-11"}
    )


def _exists(repo, uid):  # noqa: F811
    return in_transaction(repo, lambda txn: open_interview_exists(repo, txn, uid))


@pytest.mark.parametrize("state", ["created", "live"])
def test_open_interview_exists(repo, state):  # noqa: F811
    uid = "us" + uuid.uuid4().hex[:8]
    _interview(repo, uid, state)
    assert _exists(repo, uid) is True


@pytest.mark.parametrize("state", ["ended", "abandoned", "uploaded"])
def test_closed_interview_does_not_count(repo, state):  # noqa: F811
    uid = "us" + uuid.uuid4().hex[:8]
    _interview(repo, uid, state)
    assert _exists(repo, uid) is False


def test_other_users_open_interview_does_not_count(repo):  # noqa: F811
    alice, bob = ("us" + uuid.uuid4().hex[:8] for _ in range(2))
    _interview(repo, alice, "live")
    assert _exists(repo, bob) is False
    assert _exists(repo, alice) is True


def test_no_interviews(repo):  # noqa: F811
    assert _exists(repo, "us" + uuid.uuid4().hex[:8]) is False
