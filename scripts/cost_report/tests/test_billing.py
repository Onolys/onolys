import _paths  # noqa: F401
import unittest
from datetime import date, datetime, timezone

from sources import billing


def ts(*a):
    return datetime(*a, tzinfo=timezone.utc)


class BillingTests(unittest.TestCase):
    def test_pick_table_discovers_export_prefix(self):
        self.assertEqual(billing.pick_table(["other", "gcp_billing_export_v1_A_B_C"]), "gcp_billing_export_v1_A_B_C")
        self.assertIsNone(billing.pick_table(["gcp_billing_export_resource_v1_X", "x"]))

    def test_coverage_excludes_partial_first_and_last_day(self):
        cov = billing.coverage_from(ts(2026, 11, 3, 14), ts(2026, 12, 4, 6))
        self.assertEqual(cov, {"first_full_day": date(2026, 11, 4), "last_full_day": date(2026, 12, 3)})

    def test_coverage_midnight_start_keeps_first_day(self):
        cov = billing.coverage_from(ts(2026, 11, 3), ts(2026, 12, 4))
        self.assertEqual(cov["first_full_day"], date(2026, 11, 3))
        self.assertEqual(cov["last_full_day"], date(2026, 12, 3))

    def test_coverage_empty(self):
        self.assertEqual(billing.coverage_from(None, None), {"first_full_day": None, "last_full_day": None})
        self.assertIsNone(billing.coverage_from(ts(2026, 12, 4, 1), ts(2026, 12, 4, 5))["first_full_day"])

    def test_sql_is_read_only_utc_and_project_filtered(self):
        sql = billing.ROWS_SQL
        self.assertIn("project.id = @project", sql)
        self.assertIn("'UTC'", sql)
        self.assertNotIn("invoice.month", sql)
        for word in ("INSERT", "UPDATE", "DELETE", "MERGE", "DROP", "CREATE"):
            self.assertNotIn(word, sql.upper().replace("UPDATED", ""))


if __name__ == "__main__":
    unittest.main()
