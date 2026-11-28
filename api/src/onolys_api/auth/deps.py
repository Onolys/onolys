"""`current_user` dependency: Bearer ID token or X-API-Key -> (uid, auth_kind)."""

from __future__ import annotations

import hashlib
import hmac
import logging
import re
import secrets
import threading
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Annotated, Literal

from fastapi import Depends, Request
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from google.cloud.firestore_v1 import FieldFilter
from onolys_engine import ConfigError
from pydantic import BaseModel

from onolys_api import constants as c
from onolys_api import logs
from onolys_api.auth.verify import EmailNotVerified, FirebaseVerifier, InvalidToken, TokenVerifier
from onolys_api.config import Settings
from onolys_api.data import paths
from onolys_api.data.models import ApiKeyDoc
from onolys_api.data.store import Db, in_transaction, uid_query
from onolys_api.errors import ApiError
from onolys_api.repo.base import ConflictError

if TYPE_CHECKING:
    from onolys_api.repo.base import Repo

PREFIX = "onolys"
_KEY_RE = re.compile(r"^onolys_([0-9a-f]{16})_([A-Za-z0-9_-]{43})$")


def hash_secret(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def new_key() -> tuple[str, str, str]:
    """Return (key_id, full_key, secret_hash). The full key is shown to the user once."""
    key_id = secrets.token_hex(8)
    secret = secrets.token_urlsafe(32)  # 32 random bytes -> 43 chars
    return key_id, f"{PREFIX}_{key_id}_{secret}", hash_secret(secret)


def parse_key(raw: str) -> tuple[str, str] | None:
    """Return (key_id, secret) or None when the string is not shaped like a key."""
    m = _KEY_RE.match(raw)
    return (m.group(1), m.group(2)) if m else None


def secret_matches(secret: str, stored_hash: str) -> bool:
    return hmac.compare_digest(hash_secret(secret), stored_hash)


AuthKind = Literal["token", "api_key"]
LAST_USED_EVERY = timedelta(minutes=1)  # throttle writes to the key doc
_SEEN_CAP = 10_000

_bearer = HTTPBearer(auto_error=False, description="Identity Platform ID token")
_api_key = APIKeyHeader(
    name="X-API-Key", auto_error=False, description="`onolys_<id>_<secret>` (see /v1/api-key)"
)


class ApiKeyInfo(BaseModel):
    active: bool
    key_id: str | None = None
    created: datetime | None = None
    last_used_at: datetime | None = None


class ApiKeyCreated(BaseModel):
    key_id: str
    api_key: str  # `onolys_<id>_<secret>`; never retrievable again
    created: datetime


def api_key_info(repo: Repo, uid: str) -> ApiKeyInfo:
    doc = repo.active_api_key(uid)
    if doc is None:
        return ApiKeyInfo(active=False)
    return ApiKeyInfo(
        active=True, key_id=doc.id, created=doc.created, last_used_at=doc.last_used_at
    )


def issue_api_key(repo: Repo, uid: str) -> ApiKeyCreated:
    """Rotate the user's key, returning its secret only on this call."""
    now = datetime.now(UTC)
    key_id, full, digest = new_key()
    repo.rotate_api_key(uid, key_id, ApiKeyDoc(uid=uid, hash=digest, created=now), now)
    return ApiKeyCreated(key_id=key_id, api_key=full, created=now)


def revoke_current_api_key(repo: Repo, uid: str) -> None:
    repo.revoke_active_api_keys(uid, datetime.now(UTC))


def rotate_api_key(db: Db, uid: str, keyid: str, doc: ApiKeyDoc, at: datetime) -> None:
    """Revoke the user's active keys and create the new key atomically."""
    if doc.uid != uid:
        raise ValueError("document uid does not match the caller")
    new_ref = db.client.document(paths.document(c.API_KEYS_COLLECTION, keyid))

    def rotate(txn):
        if new_ref.get(transaction=txn).exists:
            raise ConflictError()
        _revoke_active_in(db, txn, uid, at)
        txn.create(new_ref, doc.to_store())

    in_transaction(db, rotate)


def revoke_active_api_keys(db: Db, uid: str, at: datetime) -> None:
    in_transaction(db, lambda txn: _revoke_active_in(db, txn, uid, at))


def _revoke_active_in(db: Db, txn, uid: str, at: datetime) -> None:
    query = uid_query(db.client.collection(paths.collection(c.API_KEYS_COLLECTION)), uid)
    for snap in query.where(filter=FieldFilter("revoked_at", "==", None)).stream(transaction=txn):
        txn.update(snap.reference, {"revoked_at": at})


def _unauthenticated() -> ApiError:
    return ApiError.of(401, "unauthenticated", "Authentication required.")


@dataclass(frozen=True)
class AuthUser:
    uid: str
    auth_kind: AuthKind


class Authenticator:
    def __init__(
        self, settings: Settings, repo: Repo, verifier: TokenVerifier | None = None
    ) -> None:
        self._repo = repo
        project = settings.auth_project or settings.gcp_project
        if verifier is None and not project:
            raise ConfigError("AUTH_PROJECT (or GCP_PROJECT) is required")
        self._verifier = verifier or FirebaseVerifier(project)
        self._seen: set[str] = set()
        self._lock = threading.Lock()

    def _ensure_user(self, uid: str) -> None:
        if uid in self._seen:
            return
        self._repo.ensure_user(uid)
        with self._lock:
            if len(self._seen) >= _SEEN_CAP:
                self._seen.clear()
            self._seen.add(uid)

    def _from_bearer(self, token: str, *, allow_unverified: bool = False) -> AuthUser:
        try:
            uid = (
                self._verifier.verify(token, allow_unverified=True)
                if allow_unverified
                else self._verifier.verify(token)
            )
            return AuthUser(uid, "token")
        except EmailNotVerified:
            raise ApiError.of(
                403, "email_unverified", "Verify your email address to continue."
            ) from None
        except InvalidToken:
            raise _unauthenticated() from None

    def _from_api_key(self, raw: str) -> AuthUser:
        parsed = parse_key(raw)
        if parsed is None:
            raise _unauthenticated()
        key_id, secret = parsed
        doc = self._repo.get_api_key(key_id)
        # always compare, so unknown ids and wrong secrets take the same path
        stored = doc.hash if doc is not None else "0" * 64
        ok = secret_matches(secret, stored)
        if doc is None or not ok or doc.revoked_at is not None:
            raise _unauthenticated()
        now = datetime.now(UTC)
        if doc.last_used_at is None or now - doc.last_used_at >= LAST_USED_EVERY:
            try:
                self._repo.mark_api_key_used(doc.uid, key_id, now)
            except Exception as e:  # noqa: BLE001 - best effort: a metadata write never fails auth
                logs.emit("api_key_last_used_failed", logging.WARNING, exc_class=type(e).__name__)
        return AuthUser(doc.uid, "api_key")

    def authenticate(
        self, bearer: str | None, api_key: str | None, *, allow_unverified: bool = False
    ) -> AuthUser:
        if bearer:
            user = self._from_bearer(bearer, allow_unverified=allow_unverified)
        elif api_key:
            user = self._from_api_key(api_key)
        else:
            raise _unauthenticated()
        self._ensure_user(user.uid)
        return user


def current_user(
    request: Request,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)] = None,
    api_key: Annotated[str | None, Depends(_api_key)] = None,
) -> AuthUser:
    """Sync on purpose: the Repo is sync, so this runs in the threadpool."""
    auth: Authenticator = request.app.state.auth
    user = auth.authenticate(creds.credentials if creds else None, api_key)
    request.state.auth_kind = user.auth_kind
    return user


def current_user_token_only(user: Annotated[AuthUser, Depends(current_user)]) -> AuthUser:
    """API keys may not manage API keys or delete the account."""
    if user.auth_kind != "token":
        raise ApiError.of(403, "forbidden", "Not allowed.")
    return user


def current_user_unverified_ok(
    request: Request,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)] = None,
    api_key: Annotated[str | None, Depends(_api_key)] = None,
) -> AuthUser:
    """Signed ID tokens only, including tokens awaiting email verification."""
    if not creds and api_key:
        raise ApiError.of(403, "forbidden", "Not allowed.")
    auth: Authenticator = request.app.state.auth
    user = auth.authenticate(creds.credentials if creds else None, None, allow_unverified=True)
    request.state.auth_kind = user.auth_kind
    return user
