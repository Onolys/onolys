"""Bearer authentication and user initialization."""

import pytest
from helpers.auth import emulator_token

from onolys_api.usage import docs as usage_docs


async def test_healthz_needs_no_auth(client):
    assert (await client.get("/v1/healthz")).status_code == 200


async def test_known_user_is_ensured_once(client, app, monkeypatch):
    calls = []
    real = usage_docs.ensure_user
    monkeypatch.setattr(usage_docs, "ensure_user", lambda db, uid: (calls.append(uid), real(db, uid)))
    token = emulator_token("u1")
    for _ in range(3):
        app.state.auth.authenticate(token)
    assert calls == ["u1"]


def test_authentication_requires_an_explicit_project():
    from onolys_engine import ConfigError

    from onolys_api.auth.deps import Authenticator
    from onolys_api.utils.config import Settings

    with pytest.raises(ConfigError, match="AUTH_PROJECT"):
        Authenticator(Settings(auth_project="", gcp_project=""), None)


def test_authentication_uses_auth_project_then_gcp_project():
    from onolys_api.auth.deps import Authenticator
    from onolys_api.utils.config import Settings

    auth = Authenticator(Settings(auth_project="auth-project", gcp_project="gcp-project"), None)
    assert auth._verifier._project == "auth-project"
    fallback = Authenticator(Settings(auth_project="", gcp_project="gcp-project"), None)
    assert fallback._verifier._project == "gcp-project"
