"""Transactional email delivery through Resend."""

from typing import Protocol

from onolys_api.utils.config import Settings
from onolys_api.utils.constants import LOCAL_ENVS, RESEND_EMAIL_URL
from onolys_api.utils.error_codes import AdapterCode
from onolys_api.utils.errors import AdapterError


class EmailSender(Protocol):
    """Transactional email delivery; failures contain safe codes only."""

    def send(
        self, to: str, subject: str, html: str, text: str, idempotency_key: str | None = None
    ) -> None:
        """Deliver both message formats and allow a retry to reuse the same delivery key."""
        ...


class RecordingSender:
    """Keep messages in memory without logging recipients or action codes."""

    def __init__(self) -> None:
        self.messages: list[dict[str, str]] = []

    def send(
        self, to: str, subject: str, html: str, text: str, idempotency_key: str | None = None
    ) -> None:
        """Save the message and any retry key in memory for inspection."""
        message = {"to": to, "subject": subject, "html": html, "text": text}
        if idempotency_key:
            message["idempotency_key"] = idempotency_key
        self.messages.append(message)


class UnconfiguredEmailSender:
    """Fails delivery when the deployed app lacks mail credentials."""
    def send(
        self, to: str, subject: str, html: str, text: str, idempotency_key: str | None = None
    ) -> None:
        """Report missing mail configuration through the adapter error."""
        raise AdapterError(AdapterCode.EMAIL_UNCONFIGURED)


class ResendEmailSender:
    """One bounded request, without retries or provider error text."""

    def __init__(self, api_key: str, sender: str) -> None:
        self._api_key = api_key
        self._sender = sender

    def send(
        self, to: str, subject: str, html: str, text: str, idempotency_key: str | None = None
    ) -> None:
        """Post both message formats to Resend and accept keyed duplicates as delivered."""
        import requests

        headers = {"Authorization": f"Bearer {self._api_key}"}
        if idempotency_key:  # a retried delivery of the same task must not email twice
            headers["Idempotency-Key"] = idempotency_key
        try:
            response = requests.post(
                RESEND_EMAIL_URL,
                headers=headers,
                json={
                    "from": self._sender,
                    "to": [to],
                    "subject": subject,
                    "html": html,
                    "text": text,
                },
                timeout=5,
                allow_redirects=False,
            )
        except requests.RequestException:
            raise AdapterError(AdapterCode.EMAIL_SEND_FAILED) from None
        if response.status_code == 409 and idempotency_key:
            # A retry of the same task (new reset link, so a new body) hits the stored key:
            # the first attempt was already accepted, so this is delivered, not a failure.
            from onolys_api.utils import log

            log.emit("auth_email", outcome="duplicate_suppressed", provider_status=409)
            return
        if not 200 <= response.status_code < 300:
            error = AdapterError(AdapterCode.EMAIL_SEND_FAILED)
            error.provider_status = response.status_code
            raise error


def build_email_sender(settings: Settings) -> EmailSender:
    """Use Resend with credentials or keep messages in memory in local environments."""
    if settings.resend_api_key:
        return ResendEmailSender(settings.resend_api_key, settings.email_from)
    if settings.env in LOCAL_ENVS:
        return RecordingSender()
    return UnconfiguredEmailSender()
