"""UTC reporting windows: parse, snap to whole completed days, clamp to billing coverage.

Pure stdlib. "now" is always injected so tests are deterministic.
Windows are half-open on whole UTC days: [start, end), end = 00:00 UTC today
(month-to-date for the current month).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

DEFAULT_SINCE = "30d"
_SINCE_RE = re.compile(r"^(\d+)([hd])$")
_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MONTH_RE = re.compile(r"^(\d{4})-(\d{2})$")


class WindowError(ValueError):
    """Invalid or empty window request."""


@dataclass(frozen=True)
class Window:
    start: date  # first included day
    end: date  # exclusive (00:00 UTC of this day)
    label: str  # e.g. "since 30d", "day 2026-11-03", "month 2026-11"

    @property
    def days(self) -> int:
        return (self.end - self.start).days

    @property
    def empty(self) -> bool:
        return self.days <= 0


@dataclass(frozen=True)
class EffectiveWindow:
    """Requested window after clamping to billing coverage."""

    requested: Window
    start: date
    end: date  # exclusive
    notes: tuple[str, ...]  # one note per clamp applied (empty = no clamp)

    @property
    def days(self) -> int:
        return (self.end - self.start).days

    @property
    def empty(self) -> bool:
        return self.days <= 0

    @property
    def clamped(self) -> bool:
        return bool(self.notes)


def today_utc(now: datetime) -> date:
    if now.tzinfo is None:
        raise WindowError("now must be timezone-aware")
    return now.astimezone(timezone.utc).date()


def parse_since(value: str) -> int:
    """'24h'->1, '36h'->2, '7d'->7. Hours round up to whole days."""
    m = _SINCE_RE.match(value)
    if not m or int(m.group(1)) == 0:
        raise WindowError(f"invalid --since {value!r}: use Nh or Nd, e.g. 24h, 7d, 30d")
    n = int(m.group(1))
    return math.ceil(n / 24) if m.group(2) == "h" else n


def parse_day(value: str) -> date:
    if _DAY_RE.match(value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise WindowError(f"invalid --day {value!r}: use YYYY-MM-DD")


def parse_month(value: str) -> date:
    """'2026-11' -> first day of that month."""
    m = _MONTH_RE.match(value)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), 1)
        except ValueError:
            pass
    raise WindowError(f"invalid --month {value!r}: use YYYY-MM")


def _next_month(first: date) -> date:
    return date(first.year + (first.month == 12), first.month % 12 + 1, 1)


def resolve_window(
    now: datetime,
    since: str | None = None,
    day: str | None = None,
    month: str | None = None,
) -> Window:
    """Resolve exactly one window spec (default since 30d) to whole completed UTC days."""
    given = [x for x in (since, day, month) if x is not None]
    if len(given) > 1:
        raise WindowError("use only one of --since, --day, --month")
    today = today_utc(now)

    if day is not None:
        d = parse_day(day)
        if d >= today:
            raise WindowError(f"--day {day} is not a completed UTC day (today is {today})")
        return Window(d, d + timedelta(days=1), f"day {d}")

    if month is not None:
        first = parse_month(month)
        if first > today:
            raise WindowError(f"--month {month} is in the future")
        end = min(_next_month(first), today)  # current month = month-to-date
        if end <= first:
            raise WindowError(f"--month {month} has no completed UTC day yet")
        return Window(first, end, f"month {month}")

    spec = since if since is not None else DEFAULT_SINCE
    n = parse_since(spec)
    return Window(today - timedelta(days=n), today, f"since {spec}")


def clamp_window(window: Window, first_day: date | None, last_day: date | None) -> EffectiveWindow:
    """Clamp to billing coverage: first and last full day with rows (both inclusive).

    None for either bound = no coverage info on that side (no clamp).
    """
    start, end = window.start, window.end
    notes: list[str] = []
    if first_day is not None and start < first_day:
        notes.append(f"start clamped {start} -> {first_day} (first billing day)")
        start = first_day
    if last_day is not None and end > last_day + timedelta(days=1):
        end = last_day + timedelta(days=1)
        notes.append(f"end clamped to {last_day} inclusive (last billing day)")
    if start >= end:
        notes.append("no overlap with billing coverage")
    return EffectiveWindow(window, start, end, tuple(notes))


def describe(eff: EffectiveWindow) -> list[str]:
    """Plain lines to print first: effective window plus any clamp."""
    last = eff.end - timedelta(days=1)
    lines = [
        f"Window (UTC, whole days): {eff.start} .. {last} inclusive "
        f"({eff.days} days) [{eff.requested.label}]"
    ]
    lines += [f"  note: {n}" for n in eff.notes]
    return lines
