import _paths  # noqa: F401
import unittest

from sources import eval_usage, usage

FORBIDDEN = ("transcript", "title", "goal", "report", "text", "error", "client")


class FieldSelectionTests(unittest.TestCase):
    def test_selected_fields_exclude_sensitive_content(self):
        lists = [usage.SESSION_FIELDS, usage.RUN_FIELDS, usage.RECORDING_FIELDS, usage.INTERVIEW_FIELDS,
                 usage.USAGE_FIELDS, eval_usage.CELL_FIELDS]
        for fields in lists:
            for f in fields:
                for bad in FORBIDDEN:
                    # latest_report_version is a number, not report text
                    if f == "latest_report_version":
                        continue
                    self.assertNotIn(bad, f, f)

    def test_expected_fields_present(self):
        self.assertIn("run_info.usage", usage.RUN_FIELDS)
        for f in ("counted", "units", "unit_kept", "cap_date"):
            self.assertNotIn(f, usage.RUN_FIELDS)
        for f in ("charge.month", "charge.state", "charge.units"):
            self.assertIn(f, usage.SESSION_FIELDS)
        self.assertIn("reservation_month", usage.INTERVIEW_FIELDS)
        self.assertNotIn("reservation_date", usage.INTERVIEW_FIELDS)
        self.assertIn("month", usage.USAGE_FIELDS)
        self.assertNotIn("date", usage.USAGE_FIELDS)
        self.assertIn("duration_ms", usage.RECORDING_FIELDS)
        self.assertIn("duration_s", usage.INTERVIEW_FIELDS)
        for f in ("usage", "usage_cost_usd", "eval_run_id", "ended"):
            self.assertIn(f, eval_usage.CELL_FIELDS)

    def test_collection_names_match_api_constants(self):
        self.assertEqual((usage.SESSIONS, usage.RUNS, usage.RECORDINGS, usage.INTERVIEWS),
                         ("sessions", "runs", "recordings", "interviews"))
        self.assertEqual(eval_usage.CELLS, "eval_cells")

    def test_no_top_level_cloud_imports(self):
        import ast
        from pathlib import Path
        for path in (Path(usage.__file__).parent).glob("*.py"):
            for node in ast.parse(path.read_text()).body:
                names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                         else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
                for n in names:
                    self.assertNotEqual(n.split(".")[0] in ("google", "httpx"), True, f"{path.name}: {n}")


if __name__ == "__main__":
    unittest.main()
