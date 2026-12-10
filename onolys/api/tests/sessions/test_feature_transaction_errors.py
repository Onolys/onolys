"""Repository error mapping at the shared transaction boundary."""

import pytest
from google.api_core.exceptions import NotFound
from google.auth.credentials import AnonymousCredentials
from google.cloud import firestore

from onolys_api.external.firestore.store import Db, NotFoundError
from onolys_api.sessions import lifecycle as sessions_lifecycle


@pytest.mark.parametrize("error", [NotFound("deleted during commit"), ValueError("attempt failed")])
def test_transaction_errors_keep_their_public_meaning(monkeypatch, tmp_path, error):
    from onolys_api.external.gcs.local import LocalBlobStore

    client = firestore.Client(project="demo-error-mapping", credentials=AnonymousCredentials())
    repo = Db(client, LocalBlobStore(tmp_path))

    def fail(client, callback):
        raise error

    monkeypatch.setattr("onolys_api.sessions.lifecycle.in_transaction", fail)
    try:
        with pytest.raises(NotFoundError if isinstance(error, NotFound) else ValueError) as caught:
            sessions_lifecycle.cancel_session(repo, "u", "s")
        if isinstance(error, ValueError):
            assert caught.value is error
        else:
            assert caught.value.__suppress_context__
    finally:
        client.close()
