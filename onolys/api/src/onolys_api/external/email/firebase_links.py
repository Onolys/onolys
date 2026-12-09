"""Firebase account lookup and trusted email action codes."""

from dataclasses import dataclass
from typing import Protocol
from urllib.parse import parse_qs, urlsplit

from firebase_admin.auth import EmailNotFoundError, UserDisabledError, UserNotFoundError
from firebase_admin.exceptions import FirebaseError

from onolys_api.utils.config import Settings
from onolys_api.utils.error_codes import AdapterCode
from onolys_api.utils.errors import AdapterError


@dataclass(frozen=True)
class AuthAccount:
    """The trusted account record mail flows use to decide where and whether to send."""
    email: str
    email_verified: bool = False
    disabled: bool = False


class AuthLinks(Protocol):
    """Trusted account lookup and action codes; SDK links never leave this boundary."""

    def get_user(self, uid: str) -> AuthAccount:
        """Look up the trusted delivery address and account state by user ID."""
        ...
    def verification(self, uid: str) -> str:
        """Issue the action code used to confirm an account's email address."""
        ...
    def password_reset(self, email: str) -> str | None:
        """Issue an action code when the account can receive a password reset."""
        ...


class FirebaseAuthLinks:
    """Lazy Admin SDK access. Only action codes and trusted account data escape."""

    def __init__(self, project: str, app_base_url: str, *, auth_sdk=None) -> None:
        self._project = project
        self._base_url = app_base_url
        self._sdk = auth_sdk
        self._app = None

    def _auth(self):
        """Reuse the injected SDK or load Firebase Admin for the configured project."""
        if self._sdk is not None:
            return self._sdk
        from firebase_admin import auth

        from onolys_api.external.firebase_auth.verify import firebase_app

        self._app = firebase_app(self._project)
        self._sdk = auth
        return auth

    def get_user(self, uid: str) -> AuthAccount:
        """Read Firebase account state and report a safe error if no address is available."""
        try:
            sdk = self._auth()
            user = sdk.get_user(uid, **self._app_kwargs())
        except (FirebaseError, ValueError):
            raise AdapterError(AdapterCode.AUTH_LINKS_FAILED) from None
        if not isinstance(user.email, str) or not user.email:
            raise AdapterError(AdapterCode.AUTH_LINKS_FAILED)
        return AuthAccount(user.email, user.email_verified, user.disabled)

    def _app_kwargs(self) -> dict:
        """Pass the project-scoped Firebase app when one has been initialized."""
        return {"app": self._app} if self._app is not None else {}

    def _generate(self, email: str, kind: str) -> str | None:
        """Read Firebase's action code. Skip resets for missing or disabled accounts."""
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
                raise AdapterError(AdapterCode.AUTH_LINKS_FAILED)
            return codes[0]
        except (FirebaseError, ValueError) as exc:
            if kind == "reset" and isinstance(
                exc, (UserNotFoundError, EmailNotFoundError, UserDisabledError)
            ):
                return None
            raise AdapterError(AdapterCode.AUTH_LINKS_FAILED) from None

    def verification(self, uid: str) -> str:
        """Generate a code for the address stored on the Firebase account."""
        user = self.get_user(uid)
        code = self._generate(user.email, "verify")
        assert code is not None
        return code

    def password_reset(self, email: str) -> str | None:
        """Get the Firebase reset code or None for a missing or disabled account."""
        return self._generate(email, "reset")


def build_auth_links(settings: Settings) -> AuthLinks:
    """Use the Auth project or fall back to the deployment project for action codes."""
    return FirebaseAuthLinks(settings.auth_project or settings.gcp_project, settings.app_base_url)
