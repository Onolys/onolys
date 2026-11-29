"""Transactional email delivery, trusted action codes and provider selection."""

from dataclasses import dataclass
from typing import Protocol
from urllib.parse import parse_qs, urlsplit

from onolys_api.config import Settings
from onolys_api.errors import AdapterError


class EmailSender(Protocol):
    """Transactional email delivery; failures contain safe codes only."""

    def send(
        self, to: str, subject: str, html: str, text: str, idempotency_key: str | None = None
    ) -> None: ...


@dataclass(frozen=True)
class AuthAccount:
    email: str
    email_verified: bool = False
    disabled: bool = False


class AuthLinks(Protocol):
    """Trusted account lookup and action codes; SDK links never leave this boundary."""

    def get_user(self, uid: str) -> AuthAccount: ...
    def verification(self, uid: str) -> str: ...
    def password_reset(self, email: str) -> str | None: ...


class RecordingSender:
    """Keep messages in memory without logging recipients or action codes."""

    def __init__(self) -> None:
        self.messages: list[dict[str, str]] = []

    def send(
        self, to: str, subject: str, html: str, text: str, idempotency_key: str | None = None
    ) -> None:
        message = {"to": to, "subject": subject, "html": html, "text": text}
        if idempotency_key:
            message["idempotency_key"] = idempotency_key
        self.messages.append(message)


class UnconfiguredEmailSender:
    def send(
        self, to: str, subject: str, html: str, text: str, idempotency_key: str | None = None
    ) -> None:
        raise AdapterError("email_unconfigured")


class ResendEmailSender:
    """One bounded request, without retries or provider error text."""

    def __init__(self, api_key: str, sender: str) -> None:
        self._api_key = api_key
        self._sender = sender

    def send(
        self, to: str, subject: str, html: str, text: str, idempotency_key: str | None = None
    ) -> None:
        import requests

        headers = {"Authorization": f"Bearer {self._api_key}"}
        if idempotency_key:  # a retried delivery of the same task must not email twice
            headers["Idempotency-Key"] = idempotency_key
        try:
            response = requests.post(
                "https://api.resend.com/emails",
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
            raise AdapterError("email_send_failed") from None
        if response.status_code == 409 and idempotency_key:
            # A retry of the same task (new reset link, so a new body) hits the stored key:
            # the first attempt was already accepted, so this is delivered, not a failure.
            from onolys_api import logs

            logs.emit("auth_email", outcome="duplicate_suppressed", provider_status=409)
            return
        if not 200 <= response.status_code < 300:
            error = AdapterError("email_send_failed")
            error.provider_status = response.status_code
            raise error


class FirebaseAuthLinks:
    """Lazy Admin SDK access. Only action codes and trusted account data escape."""

    def __init__(self, project: str, app_base_url: str, *, auth_sdk=None) -> None:
        self._project = project
        self._base_url = app_base_url
        self._sdk = auth_sdk
        self._app = None

    def _auth(self):
        if self._sdk is not None:
            return self._sdk
        from firebase_admin import auth

        from onolys_api.auth.verify import firebase_app

        self._app = firebase_app(self._project)
        self._sdk = auth
        return auth

    def get_user(self, uid: str) -> AuthAccount:
        try:
            sdk = self._auth()
            user = sdk.get_user(uid, **self._app_kwargs())
            if not isinstance(user.email, str) or not user.email:
                raise AdapterError("auth_links_failed")
            return AuthAccount(user.email, user.email_verified, user.disabled)
        except Exception:
            raise AdapterError("auth_links_failed") from None

    def _app_kwargs(self) -> dict:
        return {"app": self._app} if self._app is not None else {}

    def _generate(self, email: str, kind: str) -> str | None:
        try:
            sdk = self._auth()
            if kind == "reset" and sdk.get_user_by_email(email, **self._app_kwargs()).disabled:
                return None
            settings = sdk.ActionCodeSettings(url=self._base_url)
            generate = (
                sdk.generate_email_verification_link
                if kind == "verify"
                else sdk.generate_password_reset_link
            )
            link = generate(email, action_code_settings=settings, **self._app_kwargs())
            codes = parse_qs(urlsplit(link).query).get("oobCode", [])
            if len(codes) != 1 or not codes[0]:
                raise AdapterError("auth_links_failed")
            return codes[0]
        except Exception as exc:
            ineligible = tuple(  # no such account / disabled: nothing to send, not an error
                c for n in ("UserNotFoundError", "EmailNotFoundError", "UserDisabledError")
                if isinstance(c := getattr(self._sdk, n, None), type)
            )
            if kind == "reset" and ineligible and isinstance(exc, ineligible):
                return None
            raise AdapterError("auth_links_failed") from None

    def verification(self, uid: str) -> str:
        user = self.get_user(uid)
        code = self._generate(user.email, "verify")
        assert code is not None
        return code

    def password_reset(self, email: str) -> str | None:
        return self._generate(email, "reset")


def build_email_sender(settings: Settings) -> EmailSender:
    if settings.resend_api_key:
        return ResendEmailSender(settings.resend_api_key, settings.email_from)
    if settings.env in {"local", "test"} or settings.pr_preview:
        return RecordingSender()
    return UnconfiguredEmailSender()


def build_auth_links(settings: Settings) -> AuthLinks:
    return FirebaseAuthLinks(settings.auth_project or settings.gcp_project, settings.app_base_url)
