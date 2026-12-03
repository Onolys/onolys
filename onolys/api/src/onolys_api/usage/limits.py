"""Per-kind daily quotas, reservation rules and usage views."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, Literal, NamedTuple, NoReturn

from onolys_api.usage import docs as usage_docs
from onolys_api.utils import constants as c
from onolys_api.utils import log
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import SESSION_AWAITING_INPUT, SESSION_RUNNING, SESSION_TRANSCRIBING
from onolys_api.utils.errors import ApiError

if TYPE_CHECKING:
    from onolys_api.external.firestore.store import Db

Kind = Literal["eval", "interview"]
Window = Literal["day"]


@dataclass(frozen=True)
class LimitDefaults:
    """Configured fallback quotas for evaluation and interview requests."""
    eval_day: int
    interview_day: int

    @classmethod
    def from_settings(cls, s: Settings) -> LimitDefaults:
        """Read the two daily quotas from application configuration."""
        return cls(s.session_cap_day, s.ai_cap_day)

    def get(self, kind: Kind, period: Window) -> int:
        """Select the fallback cap for the requested kind and period."""
        return getattr(self, f"{kind}_{period}")


def _valid(v: Any) -> bool:
    """Accept zero and positive integer overrides while rejecting booleans."""
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def _warn(kind: Kind, period: Window) -> None:
    """Log the affected quota without including the malformed value."""
    log.emit("limit_override_ignored", logging.WARNING, step=f"{kind}.{period}", outcome="ignored")


def effective_cap(user: dict[str, Any] | None, kind: Kind, period: Window, d: LimitDefaults) -> int:
    """`limits.<kind>.<period>` > default.

    A malformed leaf (non-int, bool, negative) is ignored with a value-free warning: never raises.
    """
    user = user or {}
    limits = user.get("limits")
    leaf: Any = None
    if isinstance(limits, dict):
        sub = limits.get(kind)
        if isinstance(sub, dict):
            leaf = sub.get(period)
        elif sub is not None:
            _warn(kind, period)
    elif limits is not None:
        _warn(kind, period)
    if leaf is not None:
        if _valid(leaf):
            return leaf
        _warn(kind, period)
    return d.get(kind, period)


ReserveUsageOutcome = Literal["ok", "day_cap", "concurrent"]


def decide_reserve(
    user: dict[str, Any] | None,
    day: dict[str, Any] | None,
    kind: Kind,
    d: LimitDefaults,
    max_active: int,
    units: int = 1,
) -> ReserveUsageOutcome:
    """Reserve rule: the daily cap, then the concurrent limit, which applies to
    `eval` only (`users/{uid}.max_active_runs` overrides). There is no monthly cap.
    `units` is what the action costs (an n_runs run costs n_runs): refused unless all fit."""
    user = user or {}
    field = c.KIND_FIELD[kind]
    if (day or {}).get(field, 0) + units > effective_cap(user, kind, "day", d):
        return "day_cap"
    if kind == "eval" and _at_active_limit(user, max_active):
        return "concurrent"
    return "ok"


def _at_active_limit(user: dict[str, Any], max_active: int) -> bool:
    """Check whether occupied evaluation slots have reached the account's ceiling."""
    eff = user.get("max_active_runs")
    return user.get("active_runs", 0) >= (max_active if eff is None else eff)


def decide_start(
    user: dict[str, Any] | None,
    day: dict[str, Any] | None,
    d: LimitDefaults,
    max_active: int,
    exempt: bool,
    units: int = 1,
) -> ReserveUsageOutcome:
    """Run-start rule: the eval reserve rule, except an
    `exempt` run (first AI-linked evaluation) skips the day check and still obeys
    the concurrent-run limit. A counted run costs `units` (= its n_runs)."""
    if not exempt:
        return decide_reserve(user, day, "eval", d, max_active, units)
    return "concurrent" if _at_active_limit(user or {}, max_active) else "ok"


class CancelCharge(NamedTuple):
    """New units owed on cancellation and whether it consumed part of the allowance."""
    units: int  # 0 or 1, never `n_runs`
    counted: bool  # did the session consume a unit at its end state


def decide_cancel(
    state: str, stt_operation_set: bool, run_counted: bool | None, interview_id: str | None
) -> CancelCharge:
    """Charge for a user cancel: pure, so the rule is testable without a
    database. `run_counted` is the reserved run's `counted` (None: no run reserved).
    Interview-linked sessions (same exempt predicate as `start_run`) cost 0 everywhere.
    `running` adds 0 (the run's slot was charged at start) and reports the run's `counted`."""
    if state not in c.CANCELLABLE_STATES:
        raise ValueError(f"state {state!r} cannot be cancelled")
    if interview_id:
        return CancelCharge(0, False)
    if state == SESSION_RUNNING:
        return CancelCharge(0, bool(run_counted))
    if state == SESSION_AWAITING_INPUT or (state == SESSION_TRANSCRIBING and stt_operation_set):
        return CancelCharge(1, True)
    return CancelCharge(0, False)


@dataclass(frozen=True)
class Reservation:
    """Remembers which quota and UTC day to credit when a charge is released."""
    kind: Kind
    date: str  # UTC day key the reservation was counted on


class DailyUsage(NamedTuple):
    """Current consumption, applicable ceiling and reset time for one quota."""
    used: int
    cap: int
    resets_at: datetime


class UsageSnapshot(NamedTuple):
    """The evaluation and interview allowances reported to the account owner."""
    eval: DailyUsage
    interview: DailyUsage


def utc_date(now: datetime | None = None) -> str:
    """Format a time as YYYY-MM-DD in UTC for daily quota accounting."""
    return (now or datetime.now(UTC)).astimezone(UTC).strftime("%Y-%m-%d")


def resets_at(now: datetime | None = None) -> datetime:
    """Next UTC midnight."""
    d = (now or datetime.now(UTC)).astimezone(UTC)
    return datetime(d.year, d.month, d.day, tzinfo=UTC) + timedelta(days=1)


def reserve(
    db: Db, settings: Settings, uid: str, kind: Kind, now: datetime | None = None
) -> Reservation:
    """Take one quota unit for the current day or raise the matching limit error."""
    date = utc_date(now)
    from onolys_api.usage import charge

    outcome = charge.reserve_usage(db, uid, kind, date, LimitDefaults.from_settings(settings),
                                 settings.max_active_runs)  # fmt: skip
    if outcome == "ok":
        return Reservation(kind, date)
    refuse_cap(kind, outcome)


def refuse_cap(kind: Kind, outcome: str) -> NoReturn:
    """Raise the 429 for the interview quota, concurrent evaluations or daily evaluation quota."""
    if kind == "interview":
        raise ApiError.of(429, "interview_cap_reached", c.INTERVIEW_DAILY_MESSAGE, period="day")
    if outcome == "concurrent":
        raise ApiError.of(429, "concurrent_runs", c.CONCURRENT_MESSAGE)
    raise ApiError.of(429, "daily_cap_reached", c.DAILY_MESSAGE, period="day")


def release(db: Db, uid: str, reservation: Reservation, refund: bool) -> None:
    """Settle a reservation on its original day and optionally refund the unit."""
    from onolys_api.usage import charge

    charge.release_usage(db, uid, reservation.kind, reservation.date, refund)


def usage_view(db: Db, settings: Settings, uid: str, now: datetime | None = None) -> UsageSnapshot:
    """Used / cap / resets_at per kind (UTC day), per-user overrides applied."""
    user = usage_docs.get_user(db, uid)
    user_d = user.model_dump() if user is not None else None
    defaults = LimitDefaults.from_settings(settings)
    day = usage_docs.get_usage(db, uid, utc_date(now))
    reset = resets_at(now)

    def kind_usage(kind: Kind, used: int) -> DailyUsage:
        cap = effective_cap(user_d, kind, "day", defaults)
        return DailyUsage(used=used, cap=cap, resets_at=reset)

    return UsageSnapshot(
        eval=kind_usage("eval", day.runs), interview=kind_usage("interview", day.interviews)
    )
