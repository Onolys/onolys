"""Cross-instance abuse limits for the email endpoints.

Fixed-window counters, one doc per (scope, subject, window, window index) in `email_rate/{id}`.
The doc id is an HMAC (`UID_HMAC_KEY`), so no raw email, uid or IP is stored or logged. `expires_at`
is the Firestore TTL field. The limiter only answers allow/deny; routes decide the response.
"""

import hashlib
import hmac
import ipaddress
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from google.cloud import firestore

from onolys_api.constants import EMAIL_RATE_COLLECTION
from onolys_api.data import paths
from onolys_api.data.store import in_transaction

COLLECTION = EMAIL_RATE_COLLECTION
TTL_FIELD = "expires_at"
MINUTE, HOUR = 60, 3600


class RateStore(Protocol):
    def hit(self, doc_id: str, limit: int, window_start: datetime, expires_at: datetime) -> bool:
        """Count one attempt in the window doc; False (count unchanged) if already at `limit`."""
        ...


class FirestoreRateStore:
    def __init__(self, client: firestore.Client, collection: str = COLLECTION) -> None:
        self._client = client
        self._collection = collection

    def hit(self, doc_id, limit, window_start, expires_at) -> bool:
        ref = self._client.document(paths.document(self._collection, doc_id))

        def txn_fn(txn) -> bool:
            snap = ref.get(transaction=txn)
            count = (snap.to_dict() or {}).get("count", 0) if snap.exists else 0
            if count >= limit:
                return False
            txn.set(ref, {"count": count + 1, "window_start": window_start, TTL_FIELD: expires_at})
            return True

        return in_transaction(self._client, txn_fn)

    def documents(self) -> dict[str, dict[str, Any]]:
        collection = self._client.collection(paths.collection(self._collection))
        return {d.id: d.to_dict() for d in collection.stream()}


def client_ip(header: str | None, trusted_hops: int = 1) -> str:
    """Client IP from `X-Forwarded-For`, counting `trusted_hops` proxy entries from the right.

    Each Google front end appends the address it saw, so the right-hand entries are ours and the
    left-hand ones are client-controlled. Entry `parts[-(hops+1)]`, clamped to the leftmost when
    the header is shorter; anything that is not an IP address falls back to 'unknown'.
    """
    parts = [p.strip() for p in (header or "").split(",")]
    parts = [p for p in parts if p]
    if not parts:
        return "unknown"
    candidate = parts[max(len(parts) - 1 - max(trusted_hops, 0), 0)]
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return "unknown"


class EmailRateLimiter:
    def __init__(
        self,
        store: RateStore,
        hmac_key: bytes,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._store = store
        self._key = hmac_key
        self._clock = clock

    def _hit(self, scope: str, subject: str, window_s: int, limit: int) -> bool:
        now = self._clock()
        index = int(now.timestamp()) // window_s
        start = datetime.fromtimestamp(index * window_s, UTC)
        msg = f"{scope}\x00{subject}\x00{window_s}\x00{index}".encode()
        doc_id = hmac.new(self._key, msg, hashlib.sha256).hexdigest()
        expires = start + timedelta(seconds=window_s * 2)  # TTL lags; keep past the window
        return self._store.hit(doc_id, limit, start, expires)

    def check_verify(self, uid: str) -> bool:
        """Verification email per uid: 1/60 s and 5/h."""
        return self._hit("verify", uid, MINUTE, 1) and self._hit("verify", uid, HOUR, 5)

    def check_reset(self, email: str, client_ip: str) -> bool:
        """Reset email per email-HMAC: 1/60 s and 5/h; plus per client IP 20/h."""
        e = email.strip().lower()
        # IP first: a flooding IP must not burn a victim email's slots
        return (
            self._hit("reset-ip", client_ip or "unknown", HOUR, 20)
            and self._hit("reset-email", e, MINUTE, 1)
            and self._hit("reset-email", e, HOUR, 5)
        )
