"""Per-kind monthly quotas, charge rule, and usage views."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal, NamedTuple

from onolys_api.utils import constants as c
from onolys_api.utils import log
from onolys_api.utils.config import Settings

Kind = Literal["eval", "interview"]


@dataclass(frozen=True)
class LimitDefaults:
    """Configured fallback monthly quotas for evaluation and interview requests."""
    eval_month: int
    interview_month: int

    @classmethod
    def from_settings(cls, s: Settings) -> LimitDefaults:
        """Read the monthly quotas from application configuration."""
        return cls(s.session_cap_month, s.ai_cap_month)

    def get(self, kind: Kind) -> int:
        """Select the fallback monthly cap for the requested kind."""
        return getattr(self, f"{kind}_month")


def _valid(v: Any) -> bool:
    """Accept zero and positive integer overrides while rejecting booleans."""
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def _warn(kind: Kind) -> None:
    """Log the affected quota without including the malformed value."""
    log.emit("limit_override_ignored", logging.WARNING, step=f"{kind}.month", outcome="ignored")


def effective_cap(user: dict[str, Any] | None, kind: Kind, d: LimitDefaults) -> int:
    """`limits.<kind>.month` > default.

    A malformed leaf (non-int, bool, negative) is ignored with a value-free warning: never raises.
    """
    user = user or {}
    limits = user.get("limits")
    leaf: Any = None
    if isinstance(limits, dict):
        sub = limits.get(kind)
        if isinstance(sub, dict):
            leaf = sub.get("month")
        elif sub is not None:
            _warn(kind)
    elif limits is not None:
        _warn(kind)
    if leaf is not None:
        if _valid(leaf):
            return leaf
        _warn(kind)
    return d.get(kind)


class ChargeOutcome(StrEnum):
    """Whether the requested units fit in the monthly allowance."""

    OK = "ok"
    MONTH_CAP = "month_cap"


def decide_charge(
    user: dict[str, Any] | None,
    month: dict[str, Any] | None,
    kind: Kind,
    d: LimitDefaults,
    units: int = 1,
) -> ChargeOutcome:
    """Monthly cap rule: refused unless all `units` fit the month cap (override|default)."""
    used = (month or {}).get(c.KIND_FIELD[kind], 0)
    if used + units <= effective_cap(user, kind, d):
        return ChargeOutcome.OK
    return ChargeOutcome.MONTH_CAP


class PeriodUsage(NamedTuple):
    """Current consumption, applicable ceiling and reset time for one quota."""
    used: int
    cap: int
    resets_at: datetime


class UsageSnapshot(NamedTuple):
    """The evaluation and interview allowances reported to the account owner."""
    eval: PeriodUsage
    interview: PeriodUsage


def utc_month(now: datetime | None = None) -> str:
    """Format a time as YYYY-MM in UTC for monthly quota accounting."""
    return (now or datetime.now(UTC)).astimezone(UTC).strftime("%Y-%m")


def resets_at(now: datetime | None = None) -> datetime:
    """First of next month, 00:00 UTC."""
    d = (now or datetime.now(UTC)).astimezone(UTC)
    year, month = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
    return datetime(year, month, 1, tzinfo=UTC)
