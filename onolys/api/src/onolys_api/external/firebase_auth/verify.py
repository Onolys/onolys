"""Verify identities with Firebase Admin and Google Auth."""

import threading
from collections.abc import Mapping

import firebase_admin
import requests
from cachecontrol import CacheControl
from firebase_admin import auth
from google.auth import exceptions as google_errors
from google.auth.transport.requests import Request
from google.oauth2 import id_token

from onolys_api.utils.constants import AUTH_CLOCK_SKEW_S
from onolys_api.utils.errors import ApiError

_INIT_LOCK = threading.Lock()


class InvalidToken(Exception):
    """The supplied identity is invalid."""


class EmailNotVerified(InvalidToken):
    """The user must verify their email before continuing."""


def firebase_app(project: str) -> firebase_admin.App:
    """Reuse one explicitly scoped Admin app per project."""
    if not project:
        raise ValueError("An Auth project is required")
    with _INIT_LOCK:
        try:
            return firebase_admin.get_app(f"onolys-auth-{project}")
        except ValueError:
            return firebase_admin.initialize_app(
                options={"projectId": project}, name=f"onolys-auth-{project}"
            )


def _unavailable() -> ApiError:
    """Give callers a generic 503 when signing certificates cannot be fetched."""
    return ApiError.of(503, "upstream_unavailable", "Service temporarily unavailable.")


class FirebaseVerifier:
    """Checks app users' Firebase ID tokens against the configured Auth project."""
    def __init__(self, project: str) -> None:
        self._project = project

    def verify_claims(self, token: str, *, allow_unverified: bool = False) -> dict:
        """Check the token and safe subject ID, and require verified email by default."""
        try:
            claims = auth.verify_id_token(
                token, app=firebase_app(self._project), clock_skew_seconds=AUTH_CLOCK_SKEW_S
            )
        except auth.CertificateFetchError:
            raise _unavailable() from None
        except (ValueError, auth.InvalidIdTokenError):
            raise InvalidToken from None
        if not isinstance(claims, Mapping):
            raise InvalidToken
        uid = claims.get("sub")
        if not isinstance(uid, str) or not uid or len(uid) > 128 or "/" in uid:
            raise InvalidToken
        if not allow_unverified and claims.get("email_verified") is not True:
            raise EmailNotVerified
        return dict(claims)

    def verify(self, token: str, *, allow_unverified: bool = False) -> str:
        """Extract the subject ID after Firebase accepts the token and email state."""
        return self.verify_claims(token, allow_unverified=allow_unverified)["sub"]


class GoogleInvokerVerifier:
    """Verify a Google OIDC token for one audience, and that one service account sent it.

    Google's library checks the signature, issuer, audience and expiry. `request` fetches
    Google's signing certificates; by default one with standard HTTP caching is used so
    certificates are not downloaded for every call.
    """

    def __init__(
        self, audience: str, invoker_email: str, *, request: Request | None = None
    ) -> None:
        if not audience or not invoker_email:
            raise ValueError("audience and invoker_email are required")
        self._audience = audience
        self._email = invoker_email
        self._request = request or Request(session=CacheControl(requests.Session()))

    def verify(self, token: str) -> str:
        """Accept only a Google token for the expected audience and verified service account."""
        try:
            claims = id_token.verify_oauth2_token(
                token,
                self._request,
                audience=self._audience,
                clock_skew_in_seconds=AUTH_CLOCK_SKEW_S,
            )
        except google_errors.TransportError:
            raise _unavailable() from None
        except (ValueError, google_errors.GoogleAuthError):
            raise InvalidToken from None
        if (
            not isinstance(claims, Mapping)
            or claims.get("aud") != self._audience
            or claims.get("email_verified") is not True
            or claims.get("email") != self._email
        ):
            raise InvalidToken
        return self._email
