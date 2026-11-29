"""Key activity."""


import pytest
from helpers import session_requests
from helpers.session_requests import UID

from onolys_api.data import docs as data_docs

api = session_requests.api

repo = session_requests.repo


pytestmark = pytest.mark.unit


async def test_last_used_write_failure_does_not_fail_the_request(api, repo, monkeypatch):
    from onolys_api.auth.deps import new_key
    from onolys_api.data.models import ApiKeyDoc

    key_id, full, digest = new_key()
    data_docs.create_api_key(repo, UID, key_id, ApiKeyDoc(uid=UID, hash=digest))

    def boom(db, *a, **kw):
        raise RuntimeError("firestore down")

    monkeypatch.setattr(data_docs, "mark_api_key_used", boom)
    r = await api.get("/v1/sessions", headers={"X-API-Key": full})
    assert r.status_code == 200, r.text
