import pytest

from onolys_api.auth.verify import (
    EmailNotVerified,
    FirebaseVerifier,
    GoogleInvokerVerifier,
    InvalidToken,
)


def test_firebase_uses_emulator_uid_and_verification(auth_emulator):
    verifier = FirebaseVerifier(auth_emulator.project)
    token = auth_emulator.token("u1")
    assert verifier.verify(token, allow_unverified=True) == auth_emulator.uid()
    with pytest.raises(EmailNotVerified):
        verifier.verify(token)
    assert verifier.verify(auth_emulator.token("u2")) == auth_emulator.uid("u2")
    with pytest.raises(InvalidToken):
        verifier.verify("garbage", allow_unverified=True)


def test_google_locks_audience_and_invoker(monkeypatch):
    seen = []

    def verify(token, request, **kwargs):
        seen.append((token, kwargs))
        return {"aud": "https://worker", "email": "worker@example.org", "email_verified": True}

    monkeypatch.setattr("google.oauth2.id_token.verify_oauth2_token", verify)
    assert (
        GoogleInvokerVerifier("https://worker", "worker@example.org").verify("token")
        == "worker@example.org"
    )
    assert seen == [("token", {"audience": "https://worker", "clock_skew_in_seconds": 10})]


@pytest.mark.parametrize(
    "claims",
    [
        None,
        [],
        {},
        {"aud": "https://other"},
        {"aud": "https://worker", "email": "other", "email_verified": True},
        {"aud": "https://worker", "email": "worker@example.org", "email_verified": "true"},
    ],
)
def test_google_rejects_invalid_sdk_identity(monkeypatch, claims):
    monkeypatch.setattr("google.oauth2.id_token.verify_oauth2_token", lambda *a, **kw: claims)
    with pytest.raises(InvalidToken):
        GoogleInvokerVerifier("https://worker", "worker@example.org").verify("token")


def test_firebase_requires_the_configured_project(auth_emulator):
    token = auth_emulator.token("u2")
    with pytest.raises(InvalidToken):
        FirebaseVerifier("demo-other-project").verify(token, allow_unverified=True)


def test_firebase_rejects_path_unsafe_uid(auth_emulator):
    from helpers.auth import emulator_token

    with pytest.raises(InvalidToken):
        FirebaseVerifier(auth_emulator.project).verify(emulator_token("unsafe/uid"))


@pytest.mark.parametrize("error", [ValueError("private-token-detail")])
def test_google_vendor_rejection_is_sanitized(monkeypatch, error):
    def reject(*args, **kwargs):
        raise error

    monkeypatch.setattr("google.oauth2.id_token.verify_oauth2_token", reject)
    with pytest.raises(InvalidToken) as caught:
        GoogleInvokerVerifier("https://worker", "worker@example.org").verify("secret-token")
    assert str(caught.value) == "" and caught.value.__suppress_context__


def test_google_transport_failure_keeps_public_error(monkeypatch):
    from google.auth.exceptions import TransportError

    from onolys_api.utils.errors import ApiError

    def reject(*args, **kwargs):
        raise TransportError("private-token-detail")

    monkeypatch.setattr("google.oauth2.id_token.verify_oauth2_token", reject)
    with pytest.raises(ApiError) as caught:
        GoogleInvokerVerifier("https://worker", "worker@example.org").verify("secret-token")
    assert caught.value.status == 503
    assert caught.value.details == [
        {"code": "upstream_unavailable", "message": "Service temporarily unavailable."}
    ]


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


def test_google_uses_a_certificate_caching_request_by_default():
    from cachecontrol.adapter import CacheControlAdapter

    request = GoogleInvokerVerifier("https://worker", "worker@example.org")._request
    assert isinstance(request.session.get_adapter("https://www.googleapis.com"), CacheControlAdapter)


def test_google_fetches_certificates_through_the_supplied_request(monkeypatch):
    seen = []

    def verify(token, request, **kwargs):
        seen.append(request)
        return {"aud": "https://eval", "email": "tasks@example.org", "email_verified": True}

    monkeypatch.setattr("google.oauth2.id_token.verify_oauth2_token", verify)
    request = object()
    verifier = GoogleInvokerVerifier("https://eval", "tasks@example.org", request=request)
    assert verifier.verify("token") == "tasks@example.org"
    assert seen == [request]


def test_google_requires_audience_and_invoker():
    with pytest.raises(ValueError):
        GoogleInvokerVerifier("", "tasks@example.org")
    with pytest.raises(ValueError):
        GoogleInvokerVerifier("https://eval", "")


def test_firebase_verifier_reads_claims_of_the_given_project(monkeypatch):
    seen = []

    def verify_id_token(token, *, app, clock_skew_seconds):
        seen.append((token, app.project_id))
        return {"sub": "u1", "email": "a@example.org", "email_verified": False}

    monkeypatch.setattr("firebase_admin.auth.verify_id_token", verify_id_token)
    verifier = FirebaseVerifier("demo-eval-project")
    claims = verifier.verify_claims("token", allow_unverified=True)
    assert claims["email"] == "a@example.org"
    assert seen == [("token", "demo-eval-project")]
    with pytest.raises(EmailNotVerified):
        verifier.verify_claims("token")


def test_auth_package_exports_the_reusable_verifiers():
    import onolys_api.auth as auth

    assert {"FirebaseVerifier", "GoogleInvokerVerifier", "InvalidToken", "EmailNotVerified"} <= set(
        auth.__all__
    )
