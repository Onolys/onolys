"""Bearer authentication and user initialization."""

import logging
import uuid

import pytest
from firebase_admin import auth as firebase_auth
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


def _user_token(auth_emulator, email: str, *, verified: bool) -> tuple[str, str]:
    """Create an emulator user with `email`; return (uid, ID token)."""
    from firebase_admin import auth

    uid = f"em-{uuid.uuid4().hex}"
    auth.create_user(
        uid=uid, email=email, password="emulator-password", email_verified=verified,
        app=auth_emulator.app,
    )
    return uid, emulator_token(uid)


def test_verified_user_gets_the_normalised_email(auth_emulator, app, caplog):
    suffix = uuid.uuid4().hex
    uid, token = _user_token(auth_emulator, f"Dr.Lee{suffix}@X.org", verified=True)
    try:
        with caplog.at_level(logging.DEBUG):
            user = app.state.auth.authenticate(token)
        assert user.uid == uid
        assert user.email == f"dr.lee{suffix}@x.org"
        assert "x.org" not in caplog.text.lower()
    finally:
        firebase_auth.delete_user(uid, app=auth_emulator.app)


def test_unverified_user_gets_no_email(auth_emulator, app):
    uid, token = _user_token(auth_emulator, f"unv{uuid.uuid4().hex}@example.org", verified=False)
    try:
        user = app.state.auth.authenticate(token, allow_unverified=True)
        assert user.uid == uid
        assert user.email is None
    finally:
        firebase_auth.delete_user(uid, app=auth_emulator.app)


def test_token_without_email_claim_gets_no_email(auth_emulator, app):
    signed_up = auth_emulator.request("signUp", returnSecureToken=True)  # anonymous: no email
    try:
        user = app.state.auth.authenticate(signed_up["idToken"], allow_unverified=True)
        assert user.uid == signed_up["localId"]
        assert user.email is None
    finally:
        firebase_auth.delete_user(signed_up["localId"], app=auth_emulator.app)


@pytest.mark.parametrize(
    ("claims", "expected"),
    [
        ({"email": "  Dr.Lee@X.org ", "email_verified": True}, "dr.lee@x.org"),
        ({"email": "a@b.org", "email_verified": False}, None),
        ({"email": "a@b.org"}, None),
        ({"email_verified": True}, None),
        ({"email": 7, "email_verified": True}, None),
        ({"email": "   ", "email_verified": True}, None),
    ],
)
def test_email_normalisation_rules(app, monkeypatch, claims, expected):
    monkeypatch.setattr(
        app.state.auth._verifier, "verify_claims", lambda *a, **k: {"sub": "u-claims", **claims}
    )
    assert app.state.auth.authenticate("token", allow_unverified=True).email == expected
