"""Per-kind monthly quotas, charge and run-start rules, and usage views."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Literal, NamedTuple

from onolys_api.usage import docs as usage_docs
from onolys_api.utils import constants as c
from onolys_api.utils import log
from onolys_api.utils.config import Settings

if TYPE_CHECKING:
    from onolys_api.external.firestore.store import Db

Kind = Literal["eval", "interview"]


@dataclass(frozen=True)
class LimitDefaults:
    """Configured fallback monthly quotas for evaluation and interview requests."""
    eval_month: int = 10
    interview_month: int = 5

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


ChargeOutcome = Literal["ok", "month_cap"]


def decide_charge(
    user: dict[str, Any] | None,
    month: dict[str, Any] | None,
    kind: Kind,
    d: LimitDefaults,
    units: int = 1,
) -> ChargeOutcome:
    """Monthly cap rule: refused unless all `units` fit the month cap (override|default)."""
    used = (month or {}).get(c.KIND_FIELD[kind], 0)
    return "ok" if used + units <= effective_cap(user, kind, d) else "month_cap"


def _at_active_limit(user: dict[str, Any], max_active: int) -> bool:
    """Check whether occupied evaluation slots have reached the account's ceiling."""
    eff = user.get("max_active_runs")
    return user.get("active_runs", 0) >= (max_active if eff is None else eff)


def decide_start(user: dict[str, Any] | None, max_active: int) -> Literal["ok", "concurrent"]:
    """Run-start rule: only the concurrent-run limit (`users/{uid}.max_active_runs` overrides).
    Usage is charged at submit, not here."""
    return "concurrent" if _at_active_limit(user or {}, max_active) else "ok"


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


def usage_view(db: Db, settings: Settings, uid: str, now: datetime | None = None) -> UsageSnapshot:
    """Used / cap / resets_at per kind (UTC month), per-user overrides applied."""
    user = usage_docs.get_user(db, uid)
    user_d = user.model_dump() if user is not None else None
    defaults = LimitDefaults.from_settings(settings)
    month = usage_docs.get_usage_month(db, uid, utc_month(now))
    reset = resets_at(now)

    def kind_usage(kind: Kind, used: int) -> PeriodUsage:
        cap = effective_cap(user_d, kind, defaults)
        return PeriodUsage(used=used, cap=cap, resets_at=reset)

    return UsageSnapshot(
        eval=kind_usage("eval", month.runs), interview=kind_usage("interview", month.interviews)
    )
