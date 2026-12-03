"""Document transactions."""


import threading
import uuid

import pytest
from google.api_core.exceptions import Aborted
from helpers import document_builders
from helpers.document_builders import new_ids

from onolys_api.usage import charge as usage_charge
from onolys_api.usage import docs as usage_docs
from onolys_api.usage.limits import LimitDefaults

blobs = document_builders.blobs

repo = document_builders.repo


def test_users_ensure_is_idempotent(repo):
    uid, _ = new_ids()
    assert usage_docs.get_user(repo, uid) is None
    u1 = usage_docs.ensure_user(repo, uid)
    u2 = usage_docs.ensure_user(repo, uid)
    assert u1.created_at == u2.created_at


def _reserve_in_parallel(repo, u, kinds, defaults, max_active=1000):
    from concurrent.futures import ThreadPoolExecutor

    barrier = threading.Barrier(len(kinds))

    def reserve(kind):
        barrier.wait(timeout=30)
        return usage_charge.reserve_usage(repo, u, kind, "2026-11-20", defaults, max_active)

    with ThreadPoolExecutor(len(kinds)) as ex:
        return list(ex.map(reserve, kinds))


def test_usage_increments_atomically_per_uid_date(repo):
    uid, _ = new_ids()
    assert usage_docs.get_usage(repo, uid, "2026-11-20").runs == 0
    for _ in range(3):
        assert usage_charge.reserve_usage(repo, uid, "eval", "2026-11-20", LimitDefaults(5, 5), 5) == "ok"
    assert usage_docs.get_usage(repo, uid, "2026-11-20").runs == 3
    assert usage_docs.get_usage(repo, new_ids()[0], "2026-11-20").runs == 0
    assert usage_docs.get_usage(repo, uid, "2026-11-21").runs == 0


@pytest.mark.parametrize(
    "exc",
    [
        Aborted("409 Transaction lock timeout."),
    ],
)
def test_cap_txns_survive_contention(repo, monkeypatch, exc):
    """reserve_usage/release_usage use the shared retry for a raw Aborted."""
    u, day = f"u-{uuid.uuid4().hex[:8]}", "2026-11-20"
    real, calls = repo.client.transaction, []

    def flaky(*a, **kw):
        calls.append(1)
        if len(calls) <= 2:
            raise exc
        return real(*a, **kw)

    monkeypatch.setattr(repo.client, "transaction", flaky)
    assert usage_charge.reserve_usage(repo, u, "eval", day, LimitDefaults(5, 5), 2) == "ok"
    assert len(calls) == 3
    calls.clear()
    usage_charge.release_usage(repo, u, "eval", day, refund=True)
    assert len(calls) == 3


@pytest.mark.parametrize("kind", ["eval", "interview"])
def test_parallel_reserve_day_cap_3_per_kind(repo, kind):
    u = f"u-{uuid.uuid4().hex[:8]}"
    defaults = LimitDefaults(3, 3)
    for _ in range(2):
        assert usage_charge.reserve_usage(repo, u, kind, "2026-11-20", defaults, 1000) == "ok"
    outs = _reserve_in_parallel(repo, u, [kind] * 2, defaults)
    assert outs.count("ok") == 1 and outs.count("day_cap") == 1
    day = usage_docs.get_usage(repo, u, "2026-11-20")
    assert day.runs + day.interviews == 3


def test_parallel_reserve_mixed_kinds(repo):
    u = f"u-{uuid.uuid4().hex[:8]}"
    outs = _reserve_in_parallel(repo, u, ["eval", "interview"] * 2, LimitDefaults(1, 1))
    assert outs.count("ok") == 2 and outs.count("day_cap") == 2
    day = usage_docs.get_usage(repo, u, "2026-11-20")
    assert (day.runs, day.interviews) == (1, 1)
    assert usage_docs.get_user(repo, u).active_runs == 1


def test_reserve_usage_refusal_writes_nothing_and_release_floors_at_zero(repo):
    u, day = f"u-{uuid.uuid4().hex[:8]}", "2026-11-20"
    d = LimitDefaults(1, 1)
    assert usage_charge.reserve_usage(repo, u, "eval", day, d, 5) == "ok"
    assert usage_charge.reserve_usage(repo, u, "eval", day, d, 5) == "day_cap"
    assert usage_docs.get_usage(repo, u, day).runs == 1
    usage_charge.release_usage(repo, u, "eval", day, refund=True)
    usage_charge.release_usage(repo, u, "eval", day, refund=True)
    assert usage_docs.get_usage(repo, u, day).runs == 0
    assert usage_docs.get_user(repo, u).active_runs == 0
