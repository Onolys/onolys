"""Public auth boundary: bearer verification, allowlist, always-on auth."""

import pytest
from fastapi.testclient import TestClient
from helpers.app import AUTH, ENV, TASK_CLAIMS, Verifier, client
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.errors import ApiError
from pydantic import ValidationError

from onolys_eval_backend import create_app
from onolys_eval_backend.config import EvalConfig


@pytest.mark.parametrize("path", ["/v1/me", "/healthz", "/v1/missing", "/docs"])
def test_anonymous_is_401(path):
    assert client().get(path).status_code == 401


def test_non_allowlisted_is_403():
    response = client(claims={"sub": "outsider", "email": "outsider@example.com", "email_verified": True}).get(
        "/v1/me", headers=AUTH
    )
    assert response.status_code == 403
    assert response.json()["error"]["message"] == ErrorCode.NO_ACCESS.message
    assert response.json()["error"]["code"] == ErrorCode.NO_ACCESS.code


def test_unverified_email_is_403():
    response = client(claims={"email": "alice@example.com", "email_verified": False}).get(
        "/v1/me", headers=AUTH
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "email_unverified"
    assert response.json()["error"]["message"] == ErrorCode.EMAIL_UNVERIFIED.message


def test_token_without_uid_cannot_create_a_user_session():
    response = client(claims={"email": "alice@example.com", "email_verified": True}).get(
        "/v1/me", headers=AUTH
    )
    assert response.status_code == 401
    assert response.headers["cache-control"] == "private, no-store"


def test_invalid_token_is_401():
    response = client().get("/v1/me", headers={"Authorization": "Bearer bad"})
    assert response.status_code == 401


def test_cert_outage_is_503():
    class Down:
        def verify_claims(self, token):
            raise ApiError(ErrorCode.UPSTREAM_UNAVAILABLE)

    app = create_app(EvalConfig(**ENV), verifier=Down(), task_verifier=Verifier(TASK_CLAIMS))
    assert TestClient(app).get("/v1/me", headers=AUTH).status_code == 503


def test_email_is_matched_case_insensitively_and_recorded():
    seen = []
    app = create_app(
        EvalConfig(**ENV),
        verifier=Verifier({"sub": "alice", "email": " ALICE@example.com ", "email_verified": True}),
        task_verifier=Verifier(TASK_CLAIMS),
    )

    @app.get("/v1/whoami")
    async def whoami(request: __import__("fastapi").Request):
        seen.append((request.state.user_email, request.state.user_uid))
        return {}

    assert TestClient(app).get("/v1/whoami", headers=AUTH).status_code == 200
    assert seen == [("alice@example.com", "alice")]


def test_allowed_me_and_health():
    with client() as c:
        assert c.get("/v1/me", headers=AUTH).json() == {"status": "ok"}
        assert c.get("/healthz", headers=AUTH).json() == {"status": "ok"}


@pytest.mark.parametrize(
    "env",
    [
        {"ALLOWED_EMAILS": ""},
        {"ALLOWED_EMAILS": " "},
        {"ALLOWED_EMAILS": " , "},
        {"GCP_PROJECT": "", "AUTH_PROJECT": ""},
    ],
)
def test_unsafe_auth_config_fails_at_creation(env):
    with pytest.raises(ValidationError):
        create_app(EvalConfig(**{**ENV, **env}))


def test_auth_is_always_on_even_locally():
    app = create_app(EvalConfig(**{**ENV, "ENV": "local"}), verifier=Verifier({}))
    assert TestClient(app).get("/v1/me").status_code == 401
    assert app.state.config.allowed_emails == frozenset({"alice@example.com"})


def test_auth_project_is_configured_separately_from_data_project():
    assert create_app(EvalConfig(**ENV)).state.config.auth_project == "onolys-test"
    assert create_app(EvalConfig(**{**ENV, "AUTH_PROJECT": "idp-proj"})).state.config.auth_project == "idp-proj"


def test_allowlist_middleware_refuses_empty_set():
    from onolys_eval_backend.allowlist import AllowlistMiddleware

    with pytest.raises(ValueError):
        AllowlistMiddleware(lambda *a: None, Verifier({}), frozenset())
