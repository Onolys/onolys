"""API key ownership, rotation and token-only route guards."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.security import HTTPAuthorizationCredentials
from helpers.auth import bearer, emulator_token

from onolys_api.auth import deps
from onolys_api.auth.deps import hash_secret, new_key, parse_key
from onolys_api.data import docs as data_docs
from onolys_api.data.models import ApiKeyDoc
from onolys_api.errors import ApiError


def assert_401(response):
    assert response.status_code == 401
    assert response.json()["details"][0]["code"] == "unauthenticated"


# ---- API keys ----


def test_key_format_and_hash():
    key_id, full, digest = new_key()
    parsed = parse_key(full)
    assert parsed is not None and parsed[0] == key_id
    assert digest == hash_secret(parsed[1]) and digest != parsed[1] and digest not in full
    assert parse_key("onolys_zz_short") is None


async def test_api_key_lifecycle(client, app):
    repo = app.state.db
    h = bearer(emulator_token('alice'))
    created = (await client.post("/v1/api-key", headers=h)).json()
    key = created["api_key"]
    assert key.startswith(f"onolys_{created['key_id']}_")
    secret = parse_key(key)[1]

    stored = data_docs.active_api_key(repo, "alice")
    assert stored.hash != secret and stored.hash == hash_secret(secret)
    assert secret not in repr(stored.to_store())

    info = (await client.get("/v1/api-key", headers=h)).json()
    assert info["active"] and info["key_id"] == created["key_id"] and "api_key" not in info

    # key authenticates as the same uid, and records last_used_at
    # (a key cannot reach /api-key, so use a second token user to prove uid mapping below)
    assert data_docs.lookup_api_key_for_auth(repo, created["key_id"]).last_used_at is None
    r = await client.get("/v1/api-key", headers={"X-API-Key": key})
    assert r.status_code == 403  # authenticated, but token-only route
    assert data_docs.lookup_api_key_for_auth(repo, created["key_id"]).last_used_at is not None


async def test_api_key_refused_on_key_management(client):
    key = (await client.post("/v1/api-key", headers=bearer(emulator_token('alice')))).json()["api_key"]
    for method in ("GET", "POST", "DELETE"):
        r = await client.request(method, "/v1/api-key", headers={"X-API-Key": key})
        assert r.status_code == 403
        assert r.json()["details"][0]["code"] == "forbidden"
    # and nothing was revoked or replaced
    assert (await client.get("/v1/api-key", headers=bearer(emulator_token('alice')))).json()["active"]


async def test_regenerate_invalidates_old_key(client, app):
    repo = app.state.db
    h = bearer(emulator_token('alice'))
    old = (await client.post("/v1/api-key", headers=h)).json()
    new = (await client.post("/v1/api-key", headers=h)).json()
    assert old["key_id"] != new["key_id"]
    auth = app.state.auth
    assert auth.authenticate(None, new["api_key"]).uid == "alice"
    from onolys_api.errors import ApiError

    with pytest.raises(ApiError) as e:
        auth.authenticate(None, old["api_key"])
    assert e.value.status == 401 and e.value.details[0]["code"] == "unauthenticated"
    assert data_docs.lookup_api_key_for_auth(repo, old["key_id"]).revoked_at is not None


async def test_revoked_key_is_401_over_http(client, app):
    h = bearer(emulator_token('alice'))
    key = (await client.post("/v1/api-key", headers=h)).json()["api_key"]
    assert (await client.delete("/v1/api-key", headers=h)).status_code == 204
    assert (await client.delete("/v1/api-key", headers=h)).status_code == 204  # idempotent
    assert not (await client.get("/v1/api-key", headers=h)).json()["active"]
    r = await client.get("/v1/api-key", headers={"X-API-Key": key})
    assert_401(r)


@pytest.mark.parametrize(
    "bad",
    [
        "garbage",
        "onolys_0123456789abcdef_" + "A" * 43, # unknown id
    ],
)
async def test_bad_or_unknown_key_is_401(client, bad):
    assert_401(await client.get("/v1/api-key", headers={"X-API-Key": bad}))


async def test_wrong_secret_is_401(client):
    created = (await client.post("/v1/api-key", headers=bearer(emulator_token('alice')))).json()
    forged = f"onolys_{created['key_id']}_" + "B" * 43
    assert_401(await client.get("/v1/api-key", headers={"X-API-Key": forged}))


async def test_key_maps_to_owner_uid(client, app):
    ka = (await client.post("/v1/api-key", headers=bearer(emulator_token('alice')))).json()["api_key"]
    kb = (await client.post("/v1/api-key", headers=bearer(emulator_token('bob')))).json()["api_key"]
    assert app.state.auth.authenticate(None, ka).uid == "alice"
    user = app.state.auth.authenticate(None, kb)
    assert (user.uid, user.auth_kind) == ("bob", "api_key")


async def test_healthz_needs_no_auth(client):
    assert (await client.get("/v1/healthz")).status_code == 200


# ---- Authenticator internals (mutation survivors) ----


def _key(client_repo, secret="S" * 43, kid="0123456789abcdef", **doc):
    data_docs.create_api_key(client_repo,
        "alice", kid, ApiKeyDoc(uid="alice", hash=hash_secret(secret), **doc)
    )
    return f"onolys_{kid}_{secret}"


async def test_unknown_key_still_compares_against_a_64_char_dummy(client, app, monkeypatch):
    seen = []
    real = deps.secret_matches
    monkeypatch.setattr(deps, "secret_matches", lambda s, h: seen.append(h) or real(s, h))
    with pytest.raises(ApiError):
        app.state.auth.authenticate(None, "onolys_0123456789abcdef_" + "A" * 43)
    assert seen == ["0" * 64]


async def test_last_used_throttle_boundary(client, app, monkeypatch):
    repo = app.state.auth._db
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    key = _key(repo, last_used_at=t0)
    now = [t0 + timedelta(seconds=59)]

    class FakeDT(datetime):
        @classmethod
        def now(cls, tz=None):
            return now[0]

    monkeypatch.setattr(deps, "datetime", FakeDT)
    app.state.auth.authenticate(None, key)
    assert data_docs.lookup_api_key_for_auth(repo, "0123456789abcdef").last_used_at == t0  # inside the minute
    now[0] = t0 + deps.LAST_USED_EVERY  # exactly the interval: written
    app.state.auth.authenticate(None, key)
    assert data_docs.lookup_api_key_for_auth(repo, "0123456789abcdef").last_used_at == now[0]


async def test_seen_set_is_cleared_only_when_full(client, app, monkeypatch):
    monkeypatch.setattr(deps, "_SEEN_CAP", 3)
    a = app.state.auth
    for uid in ("u1", "u2", "u3"):
        a.authenticate(emulator_token(uid), None)
    assert a._seen == {"u1", "u2", "u3"}  # at the cap but not over: kept
    a.authenticate(emulator_token('u4'), None)
    assert a._seen == {"u4"}  # full: evicted, then the new uid recorded


async def test_current_user_records_auth_kind(client, app):
    repo = app.state.auth._db
    key = _key(repo)
    for tok, key_hdr, kind in ((emulator_token('alice'), None, "token"), (None, key, "api_key")):
        req = SimpleNamespace(app=app, state=SimpleNamespace(auth_kind=None))
        creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=tok) if tok else None
        user = deps.current_user(req, creds, key_hdr)
        assert (user.auth_kind, req.state.auth_kind) == (kind, kind)
