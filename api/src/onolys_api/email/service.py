"""Render and send auth emails; the only interpolated value is the action link."""

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from html import escape
from importlib.resources import files
from string import Template
from typing import Literal
from urllib.parse import parse_qs, urlencode, urlsplit
from uuid import uuid4

from onolys_api import logs
from onolys_api.adapters.base import AdapterError, AuthAccount, AuthLinks, EmailSender
from onolys_api.config import Settings
from onolys_api.constants import MAX_ATTEMPTS
from onolys_api.errors import ApiError
from onolys_api.tasks.errors import RetryableError
from onolys_api.tasks.handlers import Handler
from onolys_api.tasks.queue import TaskPayload, TaskQueue, task_name
from onolys_api.tasks.runner import TaskContext

EmailKind = Literal["verify", "reset"]
_NEXT = re.compile(r"^/[^/\\]")
_MODES = {"verify": "verifyEmail", "reset": "resetPassword"}


def build_action_link(
    settings: Settings, kind: EmailKind, code: str, *, next_path: str | None = None
) -> str:
    query = {"mode": _MODES[kind], "oobCode": code}
    if kind == "verify" and next_path and _NEXT.match(next_path):
        query["continueUrl"] = (
            f"{settings.app_base_url}/verify-email?{urlencode({'next': next_path})}"
        )
    return f"{settings.app_base_url}/auth/action?{urlencode(query)}"


SUBJECTS: dict[EmailKind, str] = {
    "verify": "Verify your email for Onolys",
    "reset": "Reset your Onolys password",
}


@dataclass(frozen=True)
class RenderedEmail:
    subject: str
    html: str
    text: str


def _template(name: str) -> Template:
    return Template(files("onolys_api.email").joinpath("templates", name).read_text("utf-8"))


def render_email(kind: EmailKind, link: str) -> RenderedEmail:
    return RenderedEmail(
        subject=SUBJECTS[kind],
        html=_template(f"{kind}.html.tmpl").substitute(link=escape(link, quote=True)),
        text=_template(f"{kind}.txt.tmpl").substitute(link=link),
    )


class AuthEmailService:
    def __init__(self, settings: Settings, links: AuthLinks, sender: EmailSender) -> None:
        self._settings = settings
        self._links = links
        self._sender = sender

    def _send(
        self,
        kind: EmailKind,
        to: str,
        code: str,
        next_path: str | None = None,
        idempotency_key: str | None = None,
    ) -> None:
        link = build_action_link(self._settings, kind, code, next_path=next_path)
        email = render_email(kind, link)
        if idempotency_key:
            self._sender.send(
                to, email.subject, email.html, email.text, idempotency_key=idempotency_key
            )
        else:
            self._sender.send(to, email.subject, email.html, email.text)

    def require_configured(self) -> None:
        if not self._settings.app_base_url:  # same path as a missing RESEND_API_KEY
            raise AdapterError("email_unconfigured")

    def get_account(self, uid: str) -> AuthAccount:
        return self._links.get_user(uid)

    def send_verification(
        self, uid: str, next_path: str | None = None, account: AuthAccount | None = None
    ) -> bool:
        """Send to the account's own address; False when already verified (nothing sent)."""
        self.require_configured()
        account = account or self._links.get_user(uid)
        if account.email_verified:
            return False
        self._send("verify", account.email, self._links.verification(uid), next_path)
        return True

    def send_password_reset(self, email: str, idempotency_key: str | None = None) -> bool:
        """False for unknown/disabled accounts (nothing sent). The key dedupes provider-side."""
        self.require_configured()
        code = self._links.password_reset(email)
        if code is None:
            return False
        self._send("reset", email, code, idempotency_key=idempotency_key)
        return True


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


def reset_payload(email: str, request_id: str | None) -> TaskPayload:
    """Give each request an opaque delivery key, retained by queue retries and fallback.

    Keep the task shape and name format so already queued deliveries retain their keys.
    """
    return TaskPayload(
        kind="reset-email", uid="-", sid="reset-email", email=email,
        key=uuid4().hex, n=0, request_id=request_id,
    )  # fmt: skip


def _failure_fields(exc: Exception) -> dict:
    if not isinstance(exc, AdapterError):
        return {"outcome": "send_failed"}
    code = getattr(exc, "code", None)
    return {
        "outcome": "unconfigured" if code == "email_unconfigured" else "send_failed",
        "provider_status": getattr(exc, "provider_status", None),
    }


def _verify_failed(exc: Exception, uid_hash: str):
    logs.emit("auth_email", logging.ERROR, email_kind="verify", uid_hash=uid_hash,
              exc_class=type(exc).__name__,
              **_failure_fields(exc))  # fmt: skip
    raise ApiError.of(503, "email_unavailable", "Email is temporarily unavailable.") from None


def deliver_verification(
    service: AuthEmailService, uid: str, next_path: str | None = None,
) -> None:
    """Send verification with private outcome logs and a fixed public failure."""
    uid_hash = logs.uid_hash(uid)
    try:
        service.require_configured()
        account = service.get_account(uid)
        if account.email_verified:  # nothing to send
            logs.emit("auth_email", email_kind="verify", uid_hash=uid_hash,
                      outcome="already_verified")  # fmt: skip
            return
    except Exception as exc:
        _verify_failed(exc, uid_hash)
    try:
        sent = service.send_verification(uid, next_path, account=account)
    except Exception as exc:
        _verify_failed(exc, uid_hash)
    logs.emit("auth_email", email_kind="verify", uid_hash=uid_hash,
              outcome="sent" if sent else "already_verified")  # fmt: skip


def deliver_password_reset(
    service: AuthEmailService, email: str, idempotency_key: str | None = None
) -> None:
    """In-process fallback (no queue, or enqueue failed): runs after the 202, only logged."""
    try:
        sent = service.send_password_reset(email, idempotency_key=idempotency_key)
    except Exception as exc:
        logs.emit("auth_email", logging.ERROR, email_kind="reset", exc_class=type(exc).__name__,
                  **_failure_fields(exc))  # fmt: skip
        return
    logs.emit("auth_email", email_kind="reset", outcome="sent" if sent else "unknown_account")


def enqueue_password_reset(
    queue: TaskQueue | None, email: str, request_id: str | None,
) -> str | None:
    """Enqueue before responding, or return the same delivery key for the fallback."""
    payload = reset_payload(email, request_id)
    if queue is not None:  # durable: enqueued before the 202, sent by the worker with a retry
        try:
            queue.enqueue(payload)
            return None
        except Exception as exc:  # noqa: BLE001 - never leak "known account" through a 5xx
            logs.emit("auth_email", logging.ERROR, email_kind="reset", outcome="enqueue_failed",
                      exc_class=type(exc).__name__)  # fmt: skip
    # No queue (local) or queue down. Same key as the task: a timed-out-but-landed create_task
    # cannot double-send.
    return task_name(payload)


def make_reset_email_handler(get_service: Callable[[], AuthEmailService]) -> Handler:
    """Resolve the service lazily and send with the task's stable delivery key."""

    def handle(ctx: TaskContext) -> None:
        email = ctx.payload.email
        if not email:
            return
        try:
            service = get_service()
            sent = service.send_password_reset(email, idempotency_key=task_name(ctx.payload))
        except Exception as exc:  # noqa: BLE001
            fields = _failure_fields(exc)
            final = (
                ctx.attempt >= MAX_ATTEMPTS or getattr(exc, "code", None) == "email_unconfigured"
            )
            logs.emit(
                "auth_email", logging.ERROR if final else logging.WARNING, email_kind="reset",
                exc_class=type(exc).__name__, **fields,
            )  # fmt: skip
            if final:
                return  # nothing more to try; the 2xx stops the queue
            raise RetryableError("upstream_unavailable") from None
        logs.emit("auth_email", email_kind="reset", outcome="sent" if sent else "unknown_account")

    return handle
