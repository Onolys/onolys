from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

import pytest

from onolys_api.utils.config import Settings
from onolys_api.utils.errors import AdapterError

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("adapters", ["stub", "real"])
def test_links_resolve_real_account_and_emulator_codes(auth_emulator, adapters):
    from onolys_api.external.email.firebase_links import FirebaseAuthLinks, build_auth_links

    links = build_auth_links(Settings(auth_project=auth_emulator.project, adapters=adapters))
    assert isinstance(links, FirebaseAuthLinks)
    assert links.get_user(auth_emulator.uid("u1")).email == auth_emulator.email()
    assert links.get_user(auth_emulator.uid("u2")).email_verified is True
    assert links.get_user(auth_emulator.uid("u3")).disabled is True
    verify = links.verification(auth_emulator.uid("u1"))
    reset = links.password_reset(auth_emulator.email())
    codes = {code["oobCode"]: code for code in auth_emulator.oob_codes()}
    assert codes[verify]["email"] == codes[reset]["email"] == auth_emulator.email()
    assert codes[verify]["requestType"] == "VERIFY_EMAIL"
    assert codes[reset]["requestType"] == "PASSWORD_RESET"


def test_generated_codes_work_for_verification_and_password_reset(auth_emulator):
    from firebase_admin import auth

    links = auth_emulator.links
    auth_emulator.request("update", oobCode=links.verification(auth_emulator.uid("u1")))
    assert auth.get_user(auth_emulator.uid("u1"), app=auth_emulator.app).email_verified is True
    auth_emulator.request("resetPassword", oobCode=links.password_reset(auth_emulator.email()),
                          newPassword="changed-password")
    session = auth_emulator.request("signInWithPassword", email=auth_emulator.email(),
                                    password="changed-password", returnSecureToken=True)
    assert session["localId"] == auth_emulator.uid()


@pytest.mark.parametrize(
    "next_path", ["//evil.example", "/\\evil", "https://evil.example", "", "x"]
)
def test_builder_drops_bad_next(next_path):
    from onolys_api.email.service import build_action_link

    url = build_action_link(
        Settings(app_base_url="https://app.onolys.com"), "verify", "secret", next_path=next_path
    )
    assert urlsplit(url).netloc == "app.onolys.com"
    query = parse_qs(urlsplit(url).query)
    assert query == {"mode": ["verifyEmail"], "oobCode": ["secret"]}


@pytest.mark.parametrize("kind,mode", [("verify", "verifyEmail"), ("reset", "resetPassword")])
def test_builder_encodes_code_and_safe_continue_url(kind, mode):
    from onolys_api.email.service import build_action_link

    url = build_action_link(
        Settings(app_base_url="https://onolys-staging-app.web.app"),
        kind,
        "code&extra=bad",
        next_path="/sessions?new=1",
    )
    parts = urlsplit(url)
    assert parts.netloc == "onolys-staging-app.web.app" and parts.path == "/auth/action"
    query = parse_qs(parts.query)
    assert query["mode"] == [mode] and query["oobCode"] == ["code&extra=bad"]
    if kind == "verify":
        continuation = urlsplit(query["continueUrl"][0])
        assert continuation.netloc == parts.netloc
        assert continuation.path == "/verify-email"
        assert parse_qs(continuation.query) == {"next": ["/sessions?new=1"]}
    else:
        assert "continueUrl" not in query


def test_unknown_and_disabled_reset_account_and_missing_uid(auth_emulator):
    before = auth_emulator.oob_codes()
    links = auth_emulator.links
    assert links.password_reset("nobody@example.org") is None
    assert links.password_reset(auth_emulator.email("u3")) is None
    with pytest.raises(AdapterError, match="^auth_links_failed$"):
        links.get_user("missing")
    assert auth_emulator.oob_codes() == before


def test_safe_sdk_failure_and_missing_action_code(auth_emulator, monkeypatch):
    from firebase_admin import auth
    from firebase_admin.exceptions import UnavailableError

    links = auth_emulator.links
    generate = Mock(side_effect=UnavailableError("private email"))
    monkeypatch.setattr(auth, "generate_password_reset_link", generate)
    with pytest.raises(AdapterError, match="^auth_links_failed$") as caught:
        links.password_reset(auth_emulator.email())
    assert caught.value.__cause__ is None
    generate.side_effect = None
    generate.return_value = "https://sdk.example/?apiKey=private"
    with pytest.raises(AdapterError, match="^auth_links_failed$"):
        links.password_reset(auth_emulator.email())

    generate.return_value = "https://evil.example/?mode=verifyEmail&oobCode=only-code&apiKey=private"
    assert links.password_reset(auth_emulator.email()) == "only-code"


@pytest.mark.parametrize("name", ["EmailNotFoundError", "UserNotFoundError", "UserDisabledError"])
def test_ineligible_sdk_errors_mean_no_send(auth_emulator, monkeypatch, name):
    from firebase_admin import auth

    monkeypatch.setattr(auth, "generate_password_reset_link",
                        Mock(side_effect=getattr(auth, name)("private email")))
    assert auth_emulator.links.password_reset(auth_emulator.email()) is None


def test_admin_sdk_initializes_lazily_once_per_project(auth_emulator):
    from onolys_api.external.email.firebase_links import FirebaseAuthLinks

    links = [FirebaseAuthLinks(auth_emulator.project, "https://app.onolys.com") for _ in range(2)]
    assert all(link._app is None for link in links)
    assert [link.get_user(auth_emulator.uid("u1")).email for link in links] == [auth_emulator.email()] * 2
    assert links[0]._app is links[1]._app is auth_emulator.app
