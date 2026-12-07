"""Dependencies for authenticating Identity Platform bearer tokens."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Annotated

from cachetools import TTLCache
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from onolys_engine import ConfigError

from onolys_api.external.firebase_auth.verify import (
    EmailNotVerified,
    FirebaseVerifier,
    InvalidToken,
)
from onolys_api.external.firestore.store import Db
from onolys_api.flags.service import FlagService
from onolys_api.usage import docs as usage_docs
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import SEEN_USERS_MAX, SEEN_USERS_TTL_S
from onolys_api.utils.errors import ApiError

_bearer = HTTPBearer(auto_error=False, description="Identity Platform ID token")


def _unauthenticated() -> ApiError:
    """Use the same 401 for missing and invalid bearer credentials."""
    return ApiError.of(401, "unauthenticated", "Authentication required.")


@dataclass(frozen=True)
class AuthUser:
    """Identity from a verified bearer token, used to scope access to stored data."""
    uid: str
    # Normalised address, set only when Firebase reports it verified (else None). Never log it.
    email: str | None = None


def _verified_email(claims: dict) -> str | None:
    """Return the normalised email claim only if Firebase marks the address verified."""
    email = claims.get("email")
    if claims.get("email_verified") is not True or not isinstance(email, str):
        return None
    return email.strip().lower() or None


class Authenticator:
    """Verify Identity Platform tokens and ensure each signed-in user has a usage record."""
    def __init__(self, settings: Settings, db: Db, flags: FlagService) -> None:
        self._db = db
        self._flags = flags
        project = settings.auth_project or settings.gcp_project
        if not project:
            raise ConfigError("AUTH_PROJECT (or GCP_PROJECT) is required")
        self._verifier = FirebaseVerifier(project)
        # users whose user doc this process already ensured (cachetools is not thread-safe)
        self._seen: TTLCache[str, bool] = TTLCache(maxsize=SEEN_USERS_MAX, ttl=SEEN_USERS_TTL_S)
        self._lock = threading.Lock()

    def _ensure_user(self, uid: str) -> None:
        """Create the usage record if needed, skipping users in the local TTL cache."""
        with self._lock:
            if uid in self._seen:
                return
        usage_docs.ensure_user(self._db, uid)
        with self._lock:
            self._seen[uid] = True

    def authenticate(self, bearer: str | None, *, allow_unverified: bool = False) -> AuthUser:
        """Verify the token; unless the caller opts out, require a verified, allowed email."""
        if not bearer:
            raise _unauthenticated()
        try:
            claims = self._verifier.verify_claims(bearer, allow_unverified=allow_unverified)
        except EmailNotVerified:
            raise ApiError.of(
                403, "email_unverified", "Verify your email address to continue."
            ) from None
        except InvalidToken:
            raise _unauthenticated() from None
        uid = claims["sub"]
        email = _verified_email(claims)
        if not allow_unverified and not self._flags.evaluate("app_access", email):
            raise ApiError.of(403, "no_access", "This account does not have access.")
        self._ensure_user(uid)
        return AuthUser(uid, email)


def current_user(
    request: Request,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)] = None,
) -> AuthUser:
    """Sync on purpose: the Db is sync, so this runs in the threadpool."""
    auth: Authenticator = request.app.state.auth
    return auth.authenticate(creds.credentials if creds else None)


def current_user_unverified_ok(
    request: Request,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)] = None,
) -> AuthUser:
    """Accept signed ID tokens for users awaiting email verification."""
    auth: Authenticator = request.app.state.auth
    return auth.authenticate(creds.credentials if creds else None, allow_unverified=True)
