"""Key activity."""


import pytest
from helpers import session_requests
from helpers.session_requests import UID

from onolys_api.auth import api_keys

api = session_requests.api

repo = session_requests.repo


pytestmark = pytest.mark.unit


async def test_last_used_write_failure_does_not_fail_the_request(api, repo, monkeypatch):
    from onolys_api.auth.api_keys import ApiKeyDoc
    from onolys_api.auth.deps import new_key, rotate_api_key

    key_id, full, digest = new_key()
    doc = ApiKeyDoc(uid=UID, hash=digest)
    rotate_api_key(repo, UID, key_id, doc, doc.created)

    def boom(db, *a, **kw):
        raise RuntimeError("firestore down")

    monkeypatch.setattr(api_keys, "mark_api_key_used", boom)
    r = await api.get("/v1/sessions", headers={"X-API-Key": full})
    assert r.status_code == 200, r.text
