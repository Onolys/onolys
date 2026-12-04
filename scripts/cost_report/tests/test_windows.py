import _paths  # noqa: F401
import unittest
from datetime import date, datetime, timezone

from windows import WindowError, clamp_window, describe, parse_since, resolve_window


def at(y, m, d, h=12):
    return datetime(y, m, d, h, 30, tzinfo=timezone.utc)


NOW = at(2026, 12, 4)


class SinceTests(unittest.TestCase):
    def test_24h_is_yesterday(self):
        w = resolve_window(NOW, since="24h")
        self.assertEqual((w.start, w.end), (date(2026, 12, 3), date(2026, 12, 4)))

    def test_36h_rounds_up_to_two_days(self):
        self.assertEqual(parse_since("36h"), 2)
        w = resolve_window(NOW, since="36h")
        self.assertEqual((w.start, w.end), (date(2026, 12, 2), date(2026, 12, 4)))

    def test_7d_and_30d(self):
        self.assertEqual(resolve_window(NOW, since="7d").days, 7)
        w = resolve_window(NOW, since="30d")
        self.assertEqual((w.start, w.end), (date(2026, 11, 4), date(2026, 12, 4)))

    def test_end_is_today_midnight_regardless_of_time(self):
        a = resolve_window(at(2026, 12, 4, 0), since="7d")
        b = resolve_window(at(2026, 12, 4, 23), since="7d")
        self.assertEqual(a, b)

    def test_non_utc_now_converted(self):
        from datetime import timedelta
        tz = timezone(timedelta(hours=-8))
        late_pacific = datetime(2026, 12, 3, 20, 0, tzinfo=tz)  # = 2026-12-04 04:00 UTC
        self.assertEqual(resolve_window(late_pacific, since="24h").end, date(2026, 12, 4))

    def test_invalid(self):
        for bad in ("0h", "abc", "7", "7w", "-1d", ""):
            with self.assertRaises(WindowError, msg=bad):
                resolve_window(NOW, since=bad)


class DayTests(unittest.TestCase):
    def test_past_day(self):
        w = resolve_window(NOW, day="2026-11-30")
        self.assertEqual((w.start, w.end), (date(2026, 11, 30), date(2026, 12, 1)))

    def test_today_and_future_rejected(self):
        for bad in ("2026-12-04", "2026-12-05"):
            with self.assertRaises(WindowError):
                resolve_window(NOW, day=bad)

    def test_malformed(self):
        for bad in ("2026-13-01", "2026-02-30", "20261101", "x"):
            with self.assertRaises(WindowError):
                resolve_window(NOW, day=bad)


class MonthTests(unittest.TestCase):
    def test_full_past_month(self):
        w = resolve_window(NOW, month="2026-11")
        self.assertEqual((w.start, w.end), (date(2026, 11, 1), date(2026, 12, 1)))
        self.assertEqual(w.days, 30)

    def test_year_edge_december(self):
        w = resolve_window(at(2027, 1, 15), month="2026-12")
        self.assertEqual((w.start, w.end), (date(2026, 12, 1), date(2027, 1, 1)))

    def test_leap_february(self):
        w = resolve_window(at(2028, 3, 10), month="2028-02")
        self.assertEqual(w.days, 29)
        self.assertEqual(resolve_window(at(2027, 3, 10), month="2027-02").days, 28)

    def test_current_month_is_month_to_date(self):
        w = resolve_window(NOW, month="2026-12")
        self.assertEqual((w.start, w.end), (date(2026, 12, 1), date(2026, 12, 4)))
        self.assertEqual(w.days, 3)

    def test_first_of_current_month_has_no_completed_day(self):
        with self.assertRaises(WindowError):
            resolve_window(at(2026, 12, 1), month="2026-12")

    def test_future_and_malformed(self):
        for bad in ("2027-01", "2026-13", "2026-1", "2026"):
            with self.assertRaises(WindowError):
                resolve_window(NOW, month=bad)


class ClampTests(unittest.TestCase):
    def setUp(self):
        self.w = resolve_window(NOW, since="30d")  # 2026-11-04 .. 2026-12-03 incl.

    def test_no_clamp_when_covered(self):
        e = clamp_window(self.w, date(2026, 10, 1), date(2026, 12, 3))
        self.assertEqual((e.start, e.end), (self.w.start, self.w.end))
        self.assertFalse(e.clamped)

    def test_clamp_to_first_billing_day(self):
        e = clamp_window(self.w, date(2026, 11, 20), date(2026, 12, 3))
        self.assertEqual(e.start, date(2026, 11, 20))
        self.assertEqual(e.end, self.w.end)
        self.assertEqual(len(e.notes), 1)
        self.assertEqual(e.days, 14)

    def test_clamp_to_last_billing_day_inclusive(self):
        e = clamp_window(self.w, date(2026, 10, 1), date(2026, 12, 1))
        self.assertEqual(e.end, date(2026, 12, 2))
        self.assertTrue(e.clamped)

    def test_clamp_both(self):
        e = clamp_window(self.w, date(2026, 11, 10), date(2026, 11, 20))
        self.assertEqual((e.start, e.end), (date(2026, 11, 10), date(2026, 11, 21)))
        self.assertEqual(len(e.notes), 2)

    def test_no_overlap_is_empty(self):
        e = clamp_window(self.w, date(2026, 12, 10), date(2026, 12, 20))
        self.assertTrue(e.empty)
        self.assertTrue(e.clamped)

    def test_unknown_bounds_no_clamp(self):
        e = clamp_window(self.w, None, None)
        self.assertFalse(e.clamped)

    def test_describe_prints_window_and_clamp(self):
        e = clamp_window(self.w, date(2026, 11, 20), date(2026, 12, 3))
        lines = describe(e)
        self.assertIn("2026-11-20 .. 2026-12-03", lines[0])
        self.assertIn("14 days", lines[0])
        self.assertTrue(any("clamped" in x for x in lines[1:]))


class ResolveArgsTests(unittest.TestCase):
    def test_default_is_30d(self):
        self.assertEqual(resolve_window(NOW), resolve_window(NOW, since="30d"))

    def test_only_one_flag(self):
        with self.assertRaises(WindowError):
            resolve_window(NOW, since="7d", day="2026-11-01")

    def test_naive_now_rejected(self):
        with self.assertRaises(WindowError):
            resolve_window(datetime(2026, 12, 4), since="7d")


if __name__ == "__main__":
    unittest.main()
