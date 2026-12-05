import _paths  # noqa: F401
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path

import cost_report

NOW = datetime(2026, 12, 4, 9, tzinfo=timezone.utc)


def brow(day, sku="Cloud Run CPU", service="Cloud Run", cost=10.0, cost_type="regular", credits=-1.0):
    return {"day": day, "service": service, "sku": sku, "cost_type": cost_type, "unit": "s",
            "quantity": 100.0, "cost": cost, "credits": credits}


def billing_ok(rows=None, first="2026-11-01", last="2026-12-03"):
    from datetime import date
    rows = rows if rows is not None else [brow("2026-11-20"), brow("2026-11-21")]
    return {"status": "ok", "table": "t", "rows": rows,
            "coverage": {"first_full_day": date.fromisoformat(first), "last_full_day": date.fromisoformat(last)}}


def usage_raw():
    return {"users_total": 7, "usage_counters": [], "interviews": [], "sessions": [
        {"id": "s1", "uid": "SECRET-UID", "state": "x", "created_at": "2026-11-20T10:00:00+00:00",
         "updated_at": "", "latest_report_version": 1, "interview_id": None, "transcribe_started": None,
         "runs": [{"status": "done", "usage": {"input_tokens": 5, "output_tokens": 2, "cost_usd": 0.1}}],
         "recordings": [{"duration_ms": 60000}]}]}


ANTH = {"provider": "anthropic", "status": "ok", "usage": [],
        "costs": [{"day": "2026-11-20", "workspace_id": "wp", "description": "d", "model": "m", "cost_usd": 3.0},
                  {"day": "2026-11-20", "workspace_id": "stray", "description": "d", "model": "m", "cost_usd": 1.0}]}


def fetchers(billing=None, keys=True, calls=None):
    calls = calls if calls is not None else []

    def fb(project, dataset, start, end):
        calls.append(("billing", project))
        return billing if billing is not None else billing_ok()

    def fa(key, start, end):
        calls.append(("anthropic", key))
        return ANTH if key else {"provider": "anthropic", "status": "skipped", "reason": "no key"}

    return {"billing": fb, "anthropic": fa,
            "openai": lambda key, s, e: {"provider": "openai", "status": "skipped", "reason": "no key"},
            "usage": lambda project, s, e: (calls.append(("usage", project)), usage_raw())[1],
            "eval_usage": lambda project, s, e: {"cells": [{"eval_run_id": "r", "model": "m", "usage": {"input_tokens": 1, "output_tokens": 1},
                                                            "usage_cost_usd": 0.5}]},
            "environ": {"ANTHROPIC_ADMIN_API_KEY": "k"} if keys else {},
            "secret_reader": lambda p, s: None}


def run(*argv, **kw):
    out, err = StringIO(), StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            code = cost_report.main(list(argv), now=NOW, fetchers=kw.get("fetchers") or fetchers())
        except SystemExit as e:
            code = e.code
    return code, out.getvalue(), err.getvalue()


class E2ETests(unittest.TestCase):
    def test_happy_path_exit_0_and_layers(self):
        code, out, _ = run("--env", "prod", "--since", "30d")
        self.assertEqual(code, 0, out)
        for needle in ("Layer 1", "Layer 2", "Env: prod (basis: gross)", "Window (UTC"):
            self.assertIn(needle, out)
        self.assertNotIn("SECRET-UID", out)

    def test_unmapped_workspace_and_sku_notes(self):
        f = fetchers(billing=billing_ok([brow("2026-11-20"), brow("2026-11-21", sku="Mystery Thing", service="Odd")]))
        code, out, _ = run("--env", "prod", fetchers=f)
        self.assertEqual(code, 0)
        self.assertIn("unmapped provider workspaces/projects", out)
        self.assertIn("unmapped SKUs", out)
        self.assertIn("Mystery Thing", out)

    def test_missing_key_noted_and_flagged(self):
        code, out, _ = run("--env", "prod", fetchers=fetchers(keys=False))
        self.assertEqual(code, 0)
        self.assertIn("anthropic skipped (no key)", out)
        self.assertEqual(out.count("skipped (no key)"), 2)  # one note per provider, none from layers
        self.assertNotIn("provider admin key missing", out)

    def test_secret_manager_error_distinguished(self):
        f = fetchers(keys=False)

        def denied(p, s):
            raise PermissionError("hidden")
        f["secret_reader"] = denied
        code, out, _ = run("--env", "prod", fetchers=f)
        self.assertIn("anthropic skipped (Secret Manager error: PermissionError)", out)
        self.assertNotIn("hidden", out)

    def test_empty_table_exit_3_layer1_only(self):
        empty = {"status": "empty", "table": "t", "rows": [], "coverage": {"first_full_day": None, "last_full_day": None}}
        code, out, _ = run("--env", "prod", fetchers=fetchers(billing=empty))
        self.assertEqual(code, 3)
        self.assertIn("Layer 1", out)
        self.assertNotIn("Layer 2", out)
        self.assertIn("billing export", out)

    def test_empty_billing_note_once(self):
        empty = {"status": "empty", "table": "t", "rows": [], "coverage": {"first_full_day": None, "last_full_day": None}}
        _, out, _ = run("--env", "prod", fetchers=fetchers(billing=empty))
        self.assertEqual(out.count("billing export"), 1)
        _, out, _ = run("--env", "eval", fetchers=fetchers(billing=empty))
        self.assertEqual(out.count("billing export"), 1)
        self.assertNotIn("Layer 2", out)

    def test_provider_error_is_skipped_marker_and_layers_print(self):
        f = fetchers()

        def boom(key, start, end):
            raise RuntimeError("https://x/?key=SECRETKEY")
        f["anthropic"] = boom
        code, out, _ = run("--env", "prod", fetchers=f)
        self.assertEqual(code, 0, out)
        self.assertIn("anthropic skipped (error: RuntimeError)", out)
        self.assertNotIn("SECRETKEY", out)
        self.assertIn("Layer 2", out)

    def test_empty_window_does_not_call_providers(self):
        calls = []
        f = fetchers(billing=billing_ok(first="2026-01-01", last="2026-01-31"), calls=calls)
        code, out, _ = run("--env", "prod", "--since", "30d", fetchers=f)
        self.assertEqual(code, 3)
        self.assertNotIn("anthropic", [c[0] for c in calls])
        self.assertIn("Layer 1", out)

    def test_failure_exit_1_beats_billing_missing_3_in_any_order(self):
        empty = {"status": "empty", "table": "t", "rows": [], "coverage": {"first_full_day": None, "last_full_day": None}}
        for bad_env, empty_env in (("onolys", "onolys-staging"), ("onolys-staging", "onolys")):
            f = fetchers()
            good = f["billing"]
            f["billing"] = lambda p, d, s, e, good=good, empty_env=empty_env: empty if p == empty_env else good(p, d, s, e)
            ok_usage = f["usage"]

            def usage(p, s, e, bad_env=bad_env, ok_usage=ok_usage):
                if p == bad_env:
                    raise RuntimeError("x")
                return ok_usage(p, s, e)
            f["usage"] = usage
            code, _, err = run("--env", "all", fetchers=f)
            self.assertEqual(code, 1, (bad_env, err))

    def test_missing_table_exit_3_with_notice(self):
        none = {"status": "no_table", "table": None, "rows": [], "coverage": {"first_full_day": None, "last_full_day": None}}
        code, out, _ = run("--env", "prod", fetchers=fetchers(billing=none))
        self.assertEqual(code, 3)
        self.assertIn("table not found", out)
        self.assertIn("Layer 1", out)
        self.assertNotIn("Layer 2", out)

    def test_billing_fetch_error_is_exit_3_not_crash(self):
        f = fetchers()

        def boom(*a):
            raise RuntimeError("secret detail")
        f["billing"] = boom
        code, out, _ = run("--env", "prod", fetchers=f)
        self.assertEqual(code, 3)
        self.assertIn("RuntimeError", out)
        self.assertNotIn("secret detail", out)

    def test_window_clamped_to_coverage(self):
        f = fetchers(billing=billing_ok(first="2026-11-15", last="2026-12-01"))
        code, out, _ = run("--env", "prod", "--since", "30d", fetchers=f)
        self.assertEqual(code, 0)
        self.assertIn("start clamped 2026-11-04 -> 2026-11-15", out)
        self.assertIn("end clamped", out)

    def test_env_all_runs_three_envs(self):
        calls = []
        code, out, _ = run("--env", "all", fetchers=fetchers(calls=calls))
        self.assertEqual(code, 0, out)
        self.assertEqual([c[1] for c in calls if c[0] == "billing"], ["onolys", "onolys-staging", "onolys-eval"])
        for env in ("prod", "staging", "eval"):
            self.assertIn(f"Env: {env}", out)
        self.assertEqual(len([c for c in calls if c[0] == "anthropic"]), 1)

    def test_net_flips_basis(self):
        _, out, _ = run("--net")
        self.assertIn("basis: net", out)

    def test_scenario_flows_to_layer_7(self):
        code, out, _ = run("--scenario", "users=50,sessions=20,margin=70")
        self.assertEqual(code, 0, out)
        self.assertIn("Layer 7", out)

    def test_scenario_error_exits_2(self):
        for bad in ("bogus", "users=abc", "nope=1"):
            code, _, err = run("--scenario", bad)
            self.assertEqual(code, 2, bad)
            self.assertIn("scenario", err)

    def test_csv_written_without_uids(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "o.csv"
            code, _, _ = run("--csv", str(path))
            self.assertEqual(code, 0)
            text = path.read_text()
            self.assertIn("layer", text.splitlines()[0].lower())
            self.assertNotIn("SECRET-UID", text)

    def test_no_google_or_httpx_import(self):
        import subprocess
        import sys
        code = ("import sys, importlib; sys.modules['google']=None; sys.modules['httpx']=None; "
                "sys.path.insert(0, 'scripts/cost_report'); import cost_report, pipeline")
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
