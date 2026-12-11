"""Bounded process-local projection LRU; only active groups expire with the clock."""
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from threading import RLock
from time import monotonic
from typing import Any

from cachetools import TLRUCache

from onolys_eval_backend.constants import (
    COMPARE_CACHE_MAX_ENTRIES,
    COMPARE_CACHE_TTL_S,
    TERMINAL_RUN_STATES,
)
from onolys_eval_backend.eval_sessions import canonical_sha256

type ProjectionKey = tuple[tuple[str, ...], str]


def projection_key(statuses: Mapping[str, str],
                   cells: Sequence[Mapping[str, Any]]) -> ProjectionKey:
    """Fingerprint run and cell versions, including costs that can change after completion."""
    stamp = []
    for c in cells:
        info = c.get("run_info") or {}
        # Late attempts can change usage or price after the cell's terminal timestamp.
        cost_stamp = canonical_sha256([info.get("usage"), info.get("cost_usd_est")])
        stamp.append((c["combo_key"], c["sid"], c.get("source_sid", c["sid"]),
                      c["repeat"], c["attempt"],
                      c.get("run_id") or "", c["status"], c.get("ended") or "", cost_stamp))
    return tuple(sorted(statuses)), canonical_sha256([dict(statuses), sorted(stamp)])


@dataclass
class _Entry:
    """A cached projection marked terminal when all selected runs have ended."""
    value: Any
    terminal: bool


class CompareCache:
    """Bounded in-process cache where only active projections expire with time."""
    def __init__(self, max_entries: int = COMPARE_CACHE_MAX_ENTRIES,
                 ttl: float = COMPARE_CACHE_TTL_S,
                 clock: Callable[[], float] = monotonic):
        if max_entries < 1 or ttl <= 0:
            raise ValueError("Cache size and TTL must be positive")
        self._entries: TLRUCache[ProjectionKey, _Entry] = TLRUCache(
            maxsize=max_entries,
            ttu=lambda _key, entry, now: (
                float("inf") if entry.terminal else now + ttl),
            timer=clock,
        )
        self._lock = RLock()

    def get(self, statuses: Mapping[str, str], cells: Sequence[Mapping[str, Any]]) -> Any:
        """Reuse a projection only when the selection and its latest cell snapshot still match."""
        key = projection_key(statuses, cells)
        with self._lock:
            entry = self._entries.get(key)
            return None if entry is None else entry.value

    def put(self, statuses: Mapping[str, str], cells: Sequence[Mapping[str, Any]],
            value: Any) -> None:
        """Replace the previous snapshot for the same run selection."""
        key = projection_key(statuses, cells)
        with self._lock:
            # Keep only one generation per selection.
            for old in list(self._entries):
                if old[0] == key[0]:
                    del self._entries[old]
            self._entries[key] = _Entry(value, all(s in TERMINAL_RUN_STATES
                                                   for s in statuses.values()))
