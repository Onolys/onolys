import _paths  # noqa: F401
import unittest
from contextlib import redirect_stderr
from datetime import date, datetime, timezone
from io import StringIO

import cost_report

NOW = datetime(2026, 12, 4, 9, tzinfo=timezone.utc)


def parse(*argv):
    return cost_report.build_parser().parse_args(list(argv))


class CliTests(unittest.TestCase):
    def test_defaults(self):
        a = parse()
        self.assertEqual(a.env, "prod")
        self.assertIsNone(a.since)
        self.assertIsNone(a.day)
        self.assertIsNone(a.month)
        self.assertEqual(a.scenario, [])
        self.assertFalse(a.net)
        self.assertFalse(a.doctor)
        self.assertIsNone(a.csv)
        self.assertIsNone(a.billing_dataset)
        w = cost_report.resolve_window(NOW, a.since, a.day, a.month)
        self.assertEqual((w.start, w.end), (date(2026, 11, 4), date(2026, 12, 4)))

    def test_all_flags(self):
        a = parse("--env", "all", "--month", "2026-11", "--csv", "o.csv",
                  "--scenario", "users=5", "--scenario", "users=9",
                  "--net", "--doctor", "--billing-dataset", "ds")
        self.assertEqual(a.env, "all")
        self.assertEqual(a.scenario, ["users=5", "users=9"])
        self.assertTrue(a.net and a.doctor)
        self.assertEqual(a.billing_dataset, "ds")

    def test_bad_env_rejected(self):
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            parse("--env", "dev")

    def test_only_one_window_flag(self):
        for argv in (("--since", "7d", "--day", "2026-11-01"),
                     ("--day", "2026-11-01", "--month", "2026-11"),
                     ("--since", "7d", "--month", "2026-11")):
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit, msg=argv):
                parse(*argv)

    def test_invalid_window_value_exits_2(self):
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as cm:
            cost_report.main(["--since", "abc"])
        self.assertEqual(cm.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
