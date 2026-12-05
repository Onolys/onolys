"""Transactions commit once, roll back failures, and use SDK contention retries."""

import pytest
from google.api_core.exceptions import Aborted
from google.cloud.firestore_v1.transaction import Transaction

from onolys_api.external.firestore.store import NotFoundError, in_transaction


def test_transaction_commits_and_returns_result(firestore_client):
    ref = firestore_client.document("examples/committed")

    def save(txn):
        txn.set(ref, {"value": 1})
        return "saved"

    assert in_transaction(firestore_client, save) == "saved"
    assert ref.get().to_dict() == {"value": 1}


@pytest.mark.parametrize(
    "error",
    [ValueError("attempt failed"), ValueError("Failed to commit transaction in 5 attempts."),
     NotFoundError()],
)
def test_application_error_rolls_back_without_retry(firestore_client, error):
    ref = firestore_client.document("examples/rolled-back")
    calls = []

    def fail(txn):
        calls.append(txn)
        txn.set(ref, {"value": 1})
        raise error

    with pytest.raises(type(error)) as caught:
        in_transaction(firestore_client, fail)
    assert caught.value is error
    assert len(calls) == 1
    assert not ref.get().exists


def test_read_abort_retries_with_fresh_transaction(firestore_client):
    ref = firestore_client.document("examples/read-aborted")
    calls = []

    def save(txn):
        calls.append(txn)
        ref.get(transaction=txn)
        if len(calls) == 1:
            raise Aborted("read lock timeout")
        txn.set(ref, {"value": 1})
        return "saved"

    assert in_transaction(firestore_client, save) == "saved"
    assert len(calls) == 2 and calls[0] is not calls[1]
    assert ref.get().to_dict() == {"value": 1}


def test_commit_abort_uses_native_transaction_retry(firestore_client, monkeypatch):
    original = Transaction._commit
    attempts = []
    ref = firestore_client.document("examples/commit-aborted")

    def commit(txn):
        attempts.append(txn)
        if len(attempts) == 1:
            raise Aborted("commit conflict")
        return original(txn)

    monkeypatch.setattr(Transaction, "_commit", commit)
    in_transaction(firestore_client, lambda txn: txn.set(ref, {"value": 1}))
    assert len(attempts) == 2 and attempts[0] is attempts[1]
    assert ref.get().to_dict() == {"value": 1}


def test_exhausted_native_attempts_retry_with_fresh_transaction(firestore_client, monkeypatch):
    original = Transaction._commit
    attempts = []
    ref = firestore_client.document("examples/exhausted-commit")

    def commit(txn):
        attempts.append(txn)
        if len(attempts) <= 5:
            raise Aborted("commit conflict")
        return original(txn)

    monkeypatch.setattr(Transaction, "_commit", commit)
    in_transaction(firestore_client, lambda txn: txn.set(ref, {"value": 1}))
    assert len(attempts) == 6
    assert all(txn is attempts[0] for txn in attempts[:5])
    assert attempts[5] is not attempts[0]
    assert ref.get().to_dict() == {"value": 1}


def test_queued_sessions_index_query_orders_oldest_first(firestore_client):
    """The `(uid, state, stage_started_at)` sessions index serves the oldest-queued lookup."""
    import json
    from pathlib import Path

    from google.cloud.firestore_v1.base_query import FieldFilter

    col = firestore_client.collection("sessions")
    for sid, uid, state, at in [("c", "u1", "queued", 3), ("a", "u1", "queued", 1),
                                ("b", "u1", "running", 2), ("z", "u2", "queued", 0)]:
        col.document(sid).set({"uid": uid, "state": state, "stage_started_at": at})
    q = (col.where(filter=FieldFilter("uid", "==", "u1"))
         .where(filter=FieldFilter("state", "==", "queued")).order_by("stage_started_at"))
    assert [d.id for d in q.stream()] == ["a", "c"]
    idx = json.loads(next(p for p in Path(__file__).parents if (p / "firebase").is_dir())
                     .joinpath("firebase/firestore.indexes.json").read_text())["indexes"]
    assert [f["fieldPath"] for i in idx for f in i["fields"]
            if i["collectionGroup"] == "sessions"][-3:] == ["uid", "state", "stage_started_at"]
