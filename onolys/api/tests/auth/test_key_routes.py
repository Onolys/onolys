"""Auth + /v1/api-key end to end over Db (local emulator)."""

import uuid

import httpx
import pytest
from helpers.auth import emulator_token

from onolys_api.app import create_app
from onolys_api.auth import api_keys
from onolys_api.config import Settings
from onolys_api.data import docs as data_docs
from onolys_api.data.local_blobs import LocalBlobStore

pytestmark = pytest.mark.integration


@pytest.fixture
async def fs_client(tmp_path, db_factory):
    blobs = LocalBlobStore(tmp_path / "blobs")
    repo = db_factory(blobs)
    app = create_app(Settings(env="test"), db=repo, blobs=blobs)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    ) as c:
        yield c, repo


async def test_key_lifecycle_against_emulator(fs_client):
    c, repo = fs_client
    uid = "u-" + uuid.uuid4().hex[:10]
    h = {"Authorization": "Bearer " + emulator_token(uid)}

    assert (await c.get("/v1/api-key", headers=h)).json()["active"] is False
    assert data_docs.get_user(repo, uid) is not None  # created on first sight

    old = (await c.post("/v1/api-key", headers=h)).json()
    new = (await c.post("/v1/api-key", headers=h)).json()
    assert api_keys.active_api_key(repo, uid).id == new["key_id"]
    assert api_keys.lookup_api_key_for_auth(repo, old["key_id"]).revoked_at is not None

    # API keys authenticate but are refused on key management; revoked key is 401
    assert (await c.get("/v1/api-key", headers={"X-API-Key": new["api_key"]})).status_code == 403
    assert api_keys.lookup_api_key_for_auth(repo, new["key_id"]).last_used_at is not None
    r = await c.get("/v1/api-key", headers={"X-API-Key": old["api_key"]})
    assert r.status_code == 401 and r.json()["details"][0]["code"] == "unauthenticated"

    assert (await c.delete("/v1/api-key", headers=h)).status_code == 204
    assert api_keys.active_api_key(repo, uid) is None
