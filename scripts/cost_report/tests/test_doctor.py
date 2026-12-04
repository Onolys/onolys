import _paths  # noqa: F401
import unittest

from config import load_config
from sources.doctor import run_doctor


class DoctorTests(unittest.TestCase):
    def run_it(self, environ, tables, get):
        envs = load_config()
        return run_doctor(envs, ["prod"], environ=environ, secret_reader=lambda p, s: None,
                          list_tables=lambda p, d: tables, get=get)

    def test_missing_keys_skipped_not_crash(self):
        out = "\n".join(self.run_it({}, ["gcp_billing_export_v1_X"], lambda *a: {}))
        self.assertIn("table gcp_billing_export_v1_X", out)
        self.assertIn("[anthropic] skipped: no key", out)
        self.assertIn("[openai] skipped: no key", out)

    def test_lists_workspaces_and_projects_and_reports_no_table(self):
        def get(url, headers, params):
            return {"data": [{"id": "wrkspc_1" if "workspaces" in url else "proj_1", "name": "N"}], "has_more": False}
        out = "\n".join(self.run_it({"ANTHROPIC_ADMIN_API_KEY": "a", "OPENAI_ADMIN_API_KEY": "o"}, [], get))
        self.assertIn("NO export table", out)
        self.assertIn("wrkspc_1", out)
        self.assertIn("proj_1", out)
        self.assertNotIn("sk-", out)

    def test_failure_is_reported_not_raised(self):
        def boom(*a):
            raise RuntimeError("x")
        out = "\n".join(self.run_it({"ANTHROPIC_ADMIN_API_KEY": "a"}, [], boom))
        self.assertIn("[anthropic] ERROR RuntimeError", out)

    def test_secret_manager_error_is_named_not_called_no_key(self):
        def denied(p, s):
            raise PermissionError("hidden")
        out = "\n".join(run_doctor(load_config(), ["prod"], environ={}, secret_reader=denied,
                                   list_tables=lambda p, d: [], get=lambda *a: {}))
        self.assertIn("[anthropic] skipped: Secret Manager error: PermissionError", out)
        self.assertNotIn("hidden", out)

    def test_config_has_real_billing_datasets(self):
        envs = load_config()
        self.assertEqual(envs["prod"]["billing_dataset"], "onolys_prod_billing")


if __name__ == "__main__":
    unittest.main()
