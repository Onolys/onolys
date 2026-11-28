"""Recording email and auth-link clients for local use."""

from onolys_api.adapters.base import AdapterError, AuthAccount


class FakeEmailSender:
    """In-memory email outbox, used only with stub adapters."""

    def __init__(self) -> None:
        self.messages: list[dict[str, str]] = []

    def send(
        self, to: str, subject: str, html: str, text: str, idempotency_key: str | None = None
    ) -> None:
        message = {"to": to, "subject": subject, "html": html, "text": text}
        if idempotency_key:
            message["idempotency_key"] = idempotency_key
        self.messages.append(message)


class FakeAuthLinks:
    def __init__(self, accounts: dict[str, AuthAccount] | None = None) -> None:
        self.accounts = dict(accounts or {})
        self.codes: list[tuple[str, str]] = []

    def get_user(self, uid: str) -> AuthAccount:
        try:
            return self.accounts[uid]
        except KeyError:
            raise AdapterError("auth_links_failed") from None

    def verification(self, uid: str) -> str:
        self.get_user(uid)
        self.codes.append(("verify", uid))
        return f"fake-verify-{len(self.codes)}"

    def password_reset(self, email: str) -> str | None:
        if not any(a.email == email and not a.disabled for a in self.accounts.values()):
            return None
        self.codes.append(("reset", email))
        return f"fake-reset-{len(self.codes)}"
