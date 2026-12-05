"""Flag lookup: a cached Firestore read per flag and the precedence rules."""

import logging
import threading
from collections.abc import Callable
from datetime import datetime

from cachetools import TTLCache

from onolys_api.external.firestore.doc import utcnow
from onolys_api.external.firestore.store import (
    Db,
    NotFoundError,
    get_unowned_doc,  # noqa: TID251 — flag docs are global config with no owner.
)
from onolys_api.flags.docs import FlagDoc
from onolys_api.utils import log, paths
from onolys_api.utils.constants import (
    FEATURE_FLAGS_COLLECTION,
    FLAG_CACHE_TTL_S,
    FLAG_DEFAULTS,
    FlagName,
)


class FlagService:
    """Evaluate flags for a caller, reading each flag doc at most once per TTL per process."""

    def __init__(
        self, db: Db, ttl: float = FLAG_CACHE_TTL_S, clock: Callable[[], datetime] = utcnow
    ) -> None:
        self._db = db
        # A missing doc and a failed read are cached as None, so an outage costs one read a minute.
        self._cache: TTLCache[str, FlagDoc | None] = TTLCache(
            maxsize=len(FLAG_DEFAULTS), ttl=ttl, timer=lambda: clock().timestamp()
        )
        self._lock = threading.Lock()  # cachetools is not thread-safe

    def get(self, name: FlagName) -> FlagDoc | None:
        """The flag's doc, or None when missing or unreadable. Unknown names raise KeyError."""
        if name not in FLAG_DEFAULTS:
            raise KeyError(name)
        with self._lock:
            try:
                return self._cache[name]  # one lookup: a check then a read can straddle expiry
            except KeyError:
                pass
        doc = self._read(name)
        with self._lock:
            self._cache[name] = doc
        return doc

    def _read(self, name: str) -> FlagDoc | None:
        """One Firestore read; a failure is logged by flag name only and reads as no doc."""
        try:
            path = paths.document(FEATURE_FLAGS_COLLECTION, name)
            return get_unowned_doc(self._db, path, FlagDoc)
        except NotFoundError:
            return None
        except Exception:
            log.emit("flag_read_failed", logging.WARNING, flag=name)
            return None

    def evaluate(self, name: FlagName, email: str | None) -> bool:
        """Off-list, then on-list, then the global switch, then the code default."""
        default = FLAG_DEFAULTS[name]
        doc = self.get(name)
        if doc is None:
            return default
        if email is not None:
            if email in doc.users_off:
                return False
            if email in doc.users_on:
                return True
        return default if doc.enabled is None else doc.enabled

    def resolve_all(self, email: str | None) -> dict[FlagName, bool]:
        """Every registered flag for the caller."""
        return {name: self.evaluate(name, email) for name in FLAG_DEFAULTS}
