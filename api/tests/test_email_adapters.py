from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import requests

from onolys_api.adapters.base import AdapterError
from onolys_api.config import Settings

pytestmark = pytest.mark.unit


def test_sender_selection_and_recording():
    from onolys_api.adapters import build_email_sender
    from onolys_api.adapters.real import ResendEmailSender, UnconfiguredEmailSender
    from onolys_api.email.sender import RecordingSender

    sender = build_email_sender(Settings())
    assert isinstance(sender, RecordingSender)
    sender.send("person@example.com", "subject", "<p>body</p>", "body")
    assert sender.messages == [
        {"to": "person@example.com", "subject": "subject", "html": "<p>body</p>", "text": "body"}
    ]
    assert isinstance(build_email_sender(Settings(env="staging", adapters="real")), UnconfiguredEmailSender)
    assert isinstance(
        build_email_sender(Settings(adapters="real", resend_api_key="key")), ResendEmailSender
    )


def test_unconfigured_sender():
    from onolys_api.adapters.real import UnconfiguredEmailSender

    with pytest.raises(AdapterError, match="^email_unconfigured$"):
        UnconfiguredEmailSender().send("person@example.com", "subject", "html", "text")


def test_resend_sends_idempotency_key_header(monkeypatch):
    from onolys_api.adapters.real import ResendEmailSender

    post = Mock(return_value=SimpleNamespace(status_code=202))
    monkeypatch.setattr(requests, "post", post)
    ResendEmailSender("key", "sender").send(
        "person@example.com", "subject", "html", "text", idempotency_key="reset-abc-7"
    )
    assert post.call_args.kwargs["headers"] == {
        "Authorization": "Bearer key",
        "Idempotency-Key": "reset-abc-7",
    }


def test_resend_409_with_idempotency_key_counts_as_delivered(monkeypatch):
    # Resend answers 409 (invalid_idempotent_request / concurrent_idempotent_requests) when a
    # retry reuses the key with a new body: the first attempt already went out.
    from onolys_api import logs
    from onolys_api.adapters.real import ResendEmailSender

    post = Mock(return_value=SimpleNamespace(status_code=409, text="person@example.com secret"))
    emitted = []
    monkeypatch.setattr(requests, "post", post)
    monkeypatch.setattr(logs, "emit", lambda event, *a, **kw: emitted.append((event, a, kw)))
    ResendEmailSender("key", "sender").send(
        "person@example.com", "subject", "html", "text", idempotency_key="reset-abc-7"
    )  # no raise
    assert len(emitted) == 1
    event, _, fields = emitted[0]
    assert event == "auth_email"
    assert fields["outcome"] == "duplicate_suppressed" and fields["provider_status"] == 409
    assert "person@example.com" not in repr(emitted)


def test_resend_409_without_idempotency_key_is_still_a_failure(monkeypatch):
    from onolys_api.adapters.real import ResendEmailSender

    monkeypatch.setattr(requests, "post", Mock(return_value=SimpleNamespace(status_code=409)))
    with pytest.raises(AdapterError) as caught:
        ResendEmailSender("key", "sender").send("person@example.com", "subject", "html", "text")
    assert caught.value.code == "email_send_failed" and caught.value.provider_status == 409


def test_recorder_records_idempotency_key():
    from onolys_api.email.sender import RecordingSender

    sender = RecordingSender()
    sender.send("a@example.com", "s", "h", "t", idempotency_key="k1")
    assert sender.messages[0]["idempotency_key"] == "k1"


def test_resend_request_shape(monkeypatch):
    from onolys_api.adapters.real import ResendEmailSender

    post = Mock(return_value=SimpleNamespace(status_code=202))
    monkeypatch.setattr(requests, "post", post)
    ResendEmailSender("key", "Onolys <no-reply@onolys.com>").send(
        "person@example.com", "subject", "html", "text"
    )
    post.assert_called_once_with(
        "https://api.resend.com/emails",
        headers={"Authorization": "Bearer key"},
        json={
            "from": "Onolys <no-reply@onolys.com>",
            "to": ["person@example.com"],
            "subject": "subject",
            "html": "html",
            "text": "text",
        },
        timeout=5,
        allow_redirects=False,
    )


@pytest.mark.parametrize(
    "response",
    [
        requests.Timeout("person@example.com secret"),
        SimpleNamespace(status_code=400, text="person@example.com secret"),
        SimpleNamespace(status_code=503, text="person@example.com secret"),
    ],
)
def test_resend_errors_are_safe(monkeypatch, response):
    from onolys_api.adapters.real import ResendEmailSender

    post = (
        Mock(side_effect=response)
        if isinstance(response, Exception)
        else Mock(return_value=response)
    )
    monkeypatch.setattr(requests, "post", post)
    with pytest.raises(AdapterError) as caught:
        ResendEmailSender("key", "sender").send("person@example.com", "subject", "html", "text")
    assert caught.value.code == "email_send_failed"
    assert "person@example.com" not in str(caught.value)
    assert "secret" not in str(caught.value)
    assert caught.value.__cause__ is None
    post.assert_called_once()


@pytest.mark.parametrize("adapters", ["stub", "real"])
@pytest.mark.parametrize("env,preview", [("test", False), ("local", False), ("staging", True)])
def test_email_endpoint_selection_ignores_provider_mode(adapters, env, preview):
    from onolys_api.adapters import build_email_sender
    from onolys_api.adapters.real import ResendEmailSender
    from onolys_api.email.sender import RecordingSender

    settings = Settings(env=env, adapters=adapters, pr_preview=preview)
    assert isinstance(build_email_sender(settings), RecordingSender)
    settings = Settings(env=env, adapters=adapters, pr_preview=preview, resend_api_key="test-key")
    assert isinstance(build_email_sender(settings), ResendEmailSender)


@pytest.mark.parametrize("adapters", ["stub", "real"])
@pytest.mark.parametrize("env", ["staging", "prod"])
def test_unconfigured_cloud_email_is_unavailable(adapters, env):
    from onolys_api.adapters import build_email_sender
    from onolys_api.adapters.real import UnconfiguredEmailSender

    assert isinstance(build_email_sender(Settings(env=env, adapters=adapters)), UnconfiguredEmailSender)


def test_recorder_does_not_log_private_mail(caplog):
    import logging

    from onolys_api.email.sender import RecordingSender

    with caplog.at_level(logging.DEBUG):
        RecordingSender().send("private@example.com", "private subject", "oobCode=secret", "private text")
    assert caplog.records == []
