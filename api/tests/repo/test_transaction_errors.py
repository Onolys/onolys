"""Repository error mapping at the shared transaction boundary."""

import pytest
from google.api_core.exceptions import NotFound
from google.auth.credentials import AnonymousCredentials
from google.cloud import firestore

from onolys_api.repo.base import NotFoundError
from onolys_api.repo.firestore import FirestoreRepo
from onolys_api.usage.limits import LimitDefaults


@pytest.mark.parametrize("operation", ["cancel", "release"])
@pytest.mark.parametrize("error", [NotFound("deleted during commit"), ValueError("attempt failed")])
def test_transaction_errors_keep_their_public_meaning(monkeypatch, tmp_path, operation, error):
    from onolys_api.data.local_blobs import LocalBlobStore

    client = firestore.Client(project="demo-error-mapping", credentials=AnonymousCredentials())
    repo = FirestoreRepo(client, LocalBlobStore(tmp_path))

    def fail(client, callback):
        raise error

    monkeypatch.setattr("onolys_api.usage.charge.owned", lambda *args: None)
    monkeypatch.setattr("onolys_api.usage.charge.in_transaction", fail)
    monkeypatch.setattr("onolys_api.sessions.lifecycle.in_transaction", fail)
    try:
        with pytest.raises(NotFoundError if isinstance(error, NotFound) else ValueError) as caught:
            if operation == "cancel":
                repo.cancel_session("u", "s", "2026-11-28", LimitDefaults(10, 5))
            else:
                repo.release_run_slot("u", "s", "r", refund=True, date="2026-11-28")
        if isinstance(error, ValueError):
            assert caught.value is error
        else:
            assert caught.value.__suppress_context__
    finally:
        client.close()
