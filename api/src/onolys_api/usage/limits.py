"""Per-kind daily quotas, reservation rules and usage views."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, Literal, NamedTuple, NoReturn

from onolys_api import constants as c
from onolys_api import logs
from onolys_api.config import Settings
from onolys_api.data.models import InterviewDoc
from onolys_api.errors import ApiError

if TYPE_CHECKING:
    from onolys_api.repo.base import Repo

Kind = Literal["eval", "interview"]
Period = Literal["day"]


@dataclass(frozen=True)
class LimitDefaults:
    eval_day: int
    interview_day: int

    @classmethod
    def from_settings(cls, s: Settings) -> LimitDefaults:
        return cls(s.eval_cap_day, s.ai_cap_day)

    def get(self, kind: Kind, period: Period) -> int:
        return getattr(self, f"{kind}_{period}")


def _valid(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def _warn(kind: Kind, period: Period) -> None:
    logs.emit("limit_override_ignored", logging.WARNING, step=f"{kind}.{period}", outcome="ignored")


def effective_cap(user: dict[str, Any] | None, kind: Kind, period: Period, d: LimitDefaults) -> int:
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
    units: int  # 0 or 1, never `n_runs`
    counted: bool  # did the session consume a unit at its end state


def decide_cancel(
    state: str, stt_operation_set: bool, run_counted: bool | None, interview_id: str | None
) -> CancelCharge:
    """Charge for a user cancel: pure, so the rule is testable without a
    database. `run_counted` is the reserved run's `counted` (None: no run reserved).
    Interview-linked sessions (same exempt predicate as `start_first_run`) cost 0 everywhere.
    `running` adds 0 (the run's slot was charged at start) and reports the run's `counted`."""
    if state not in c.CANCELLABLE_STATES:
        raise ValueError(f"state {state!r} cannot be cancelled")
    if interview_id:
        return CancelCharge(0, False)
    if state == "running":
        return CancelCharge(0, bool(run_counted))
    if state == "awaiting_input" or (state == "transcribing" and stt_operation_set):
        return CancelCharge(1, True)
    return CancelCharge(0, False)


@dataclass(frozen=True)
class Reservation:
    kind: Kind
    date: str  # UTC day key the reservation was counted on


@dataclass(frozen=True)
class PeriodUsage:
    used: int
    cap: int
    resets_at: datetime


@dataclass(frozen=True)
class KindUsage:
    day: PeriodUsage


@dataclass(frozen=True)
class UsageView:
    eval: KindUsage
    interview: KindUsage


def utc_date(now: datetime | None = None) -> str:
    return (now or datetime.now(UTC)).astimezone(UTC).strftime("%Y-%m-%d")


def resets_at(now: datetime | None = None) -> datetime:
    """Next UTC midnight."""
    d = (now or datetime.now(UTC)).astimezone(UTC)
    return datetime(d.year, d.month, d.day, tzinfo=UTC) + timedelta(days=1)


def reserve(
    repo: Repo, settings: Settings, uid: str, kind: Kind, now: datetime | None = None
) -> Reservation:
    date = utc_date(now)
    outcome = repo.reserve_usage(uid, kind, date, LimitDefaults.from_settings(settings),
                                 settings.max_active_runs)  # fmt: skip
    if outcome == "ok":
        return Reservation(kind, date)
    _refuse(kind, outcome)


def start_interview(
    repo: Repo, settings: Settings, uid: str, iid: str, doc: InterviewDoc
) -> Reservation:
    """Reserve one interview unit and create `doc` in ONE repo transaction: concurrent starts
    cannot both reserve. 429 when capped; 409 `conflict` when the caller already has an open one."""
    outcome = repo.create_interview_reserved(
        uid, iid, doc, LimitDefaults.from_settings(settings), settings.max_active_runs
    )
    if outcome == "ok":
        return Reservation("interview", doc.reservation_date)
    if outcome == "open_exists":
        raise ApiError.of(409, "conflict", "Another interview is already starting.")
    _refuse("interview", outcome)


def _refuse(kind: Kind, outcome: str) -> NoReturn:
    if kind == "interview":
        raise ApiError.of(429, "interview_cap_reached", c.INTERVIEW_DAILY_MESSAGE, period="day")
    if outcome == "concurrent":
        raise ApiError.of(429, "concurrent_runs", c.CONCURRENT_MESSAGE)
    raise ApiError.of(429, "daily_cap_reached", c.DAILY_MESSAGE, period="day")


def release(repo: Repo, uid: str, reservation: Reservation, refund: bool) -> None:
    repo.release_usage(uid, reservation.kind, reservation.date, refund)


def reserve_run(repo: Repo, settings: Settings, uid: str, now: datetime | None = None) -> str:
    """Reserve one eval run; returns the UTC date key to pass to `release_run`."""
    return reserve(repo, settings, uid, "eval", now).date


def release_run(repo: Repo, uid: str, date: str, refund: bool) -> None:
    release(repo, uid, Reservation("eval", date), refund)


def start_with_repair(repo: Repo, uid: str, start: Callable[[], str]) -> str:
    """Run a start transaction; when it is refused for the concurrent-run cap, first reconcile
    the user's `active_runs` against the runs that really hold a slot (a leaked slot would
    otherwise 429 the user forever) and try once more if that freed any."""
    outcome = start()
    if outcome == "concurrent" and repo.reconcile_active_runs(uid) > 0:
        outcome = start()
    return outcome


def usage_view(repo: Repo, settings: Settings, uid: str, now: datetime | None = None) -> UsageView:
    """Used / cap / resets_at per kind (UTC day), per-user overrides applied."""
    user = repo.get_user(uid)
    user_d = user.model_dump() if user is not None else None
    defaults = LimitDefaults.from_settings(settings)
    day = repo.get_usage_doc(uid, utc_date(now))
    reset = resets_at(now)

    def kind_usage(kind: Kind, used: int) -> KindUsage:
        return KindUsage(PeriodUsage(used, effective_cap(user_d, kind, "day", defaults), reset))

    return UsageView(
        eval=kind_usage("eval", day.runs), interview=kind_usage("interview", day.interviews)
    )
