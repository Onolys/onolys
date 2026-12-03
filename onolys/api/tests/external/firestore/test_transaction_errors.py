"""Transaction errors."""


import pytest
from helpers import document_builders

from onolys_api.external.firestore.store import in_transaction

blobs = document_builders.blobs

repo = document_builders.repo


def test_txn_does_not_retry_unrelated_value_error(repo):
    """Only contention is retried; a real ValueError from txn_fn surfaces at once."""
    calls = []

    def boom(txn):
        calls.append(1)
        raise ValueError("bad input")

    with pytest.raises(ValueError, match="bad input"):
        in_transaction(repo.client, boom)
    assert len(calls) == 1
