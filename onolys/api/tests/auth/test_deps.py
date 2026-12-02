"""Bearer authentication and user initialization."""

from helpers.auth import emulator_token

from onolys_api.data import docs as data_docs


async def test_healthz_needs_no_auth(client):
    assert (await client.get("/v1/healthz")).status_code == 200


async def test_known_user_is_ensured_once(client, app, monkeypatch):
    calls = []
    real = data_docs.ensure_user
    monkeypatch.setattr(data_docs, "ensure_user", lambda db, uid: (calls.append(uid), real(db, uid)))
    token = emulator_token("u1")
    for _ in range(3):
        app.state.auth.authenticate(token)
    assert calls == ["u1"]
