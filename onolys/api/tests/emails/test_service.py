from urllib.parse import parse_qs, urlsplit

import pytest
from firebase_admin import auth

from onolys_api.external.email.resend import RecordingSender
from onolys_api.utils.config import Settings

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("kind,subject", [("verify", "Verify your email for Onolys"), ("reset", "Reset your Onolys password")])
def test_templates_render_html_and_text_with_only_link_interpolation(kind, subject):
    from onolys_api.email.service import render_email

    link = 'https://app.onolys.com/auth/action?oobCode=secret&next="<tag>"'
    rendered = render_email(kind, link)
    assert rendered.subject == subject
    assert 'href="https://app.onolys.com/auth/action?oobCode=secret&amp;next=&quot;&lt;tag&gt;&quot;"' in rendered.html
    assert rendered.html.count('href=') == 1
    assert link in rendered.text
    for content in (rendered.html, rendered.text):
        assert "single-use" in content
        assert "ignore" in content.lower()


@pytest.mark.parametrize("kind,mode", [("verify", "verifyEmail"), ("reset", "resetPassword")])
def test_service_sends_trusted_recipient_and_app_host(kind, mode, auth_emulator):
    from onolys_api.email.service import AuthEmailService

    sender = RecordingSender()
    links = auth_emulator.links
    service = AuthEmailService(Settings(app_base_url="https://onolys-staging-app.web.app", email_from="Onolys <no-reply@onolys.com>"), links, sender)
    sent = service.send_verification(auth_emulator.uid("u1"), next_path="/sessions") if kind == "verify" else service.send_password_reset(auth_emulator.email())
    assert sent is True
    (message,) = sender.messages
    assert message["to"] == auth_emulator.email()
    url = next(line for line in message["text"].splitlines() if line.startswith("https://"))
    assert urlsplit(url).netloc == "onolys-staging-app.web.app"
    assert parse_qs(urlsplit(url).query)["mode"] == [mode]
    assert url.replace("&", "&amp;") in message["html"]


def test_password_reset_passes_idempotency_key_to_sender(auth_emulator):
    from onolys_api.email.service import AuthEmailService

    sender = RecordingSender()
    links = auth_emulator.links
    service = AuthEmailService(Settings(app_base_url="https://app.example.com"), links, sender)
    assert service.send_password_reset(auth_emulator.email(), idempotency_key="reset-k-1") is True
    assert sender.messages[0]["idempotency_key"] == "reset-k-1"


def test_service_skips_verified_and_unknown_accounts(auth_emulator):
    from onolys_api.email.service import AuthEmailService

    before = auth_emulator.oob_codes()
    sender = RecordingSender()
    links = auth_emulator.links
    auth.update_user(auth_emulator.uid("u1"), email_verified=True, app=auth_emulator.app)
    service = AuthEmailService(Settings(), links, sender)
    assert service.send_verification(auth_emulator.uid("u1")) is False
    assert service.send_password_reset("unknown@example.com") is False
    assert sender.messages == []
    assert auth_emulator.oob_codes() == before
