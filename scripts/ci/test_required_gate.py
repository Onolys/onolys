"""Tests for required_gate.validate (prod-ci aggregate gate). Run:
python3 -m unittest discover -s scripts/ci -p 'test_required_gate.py'
"""
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

_spec = importlib.util.spec_from_file_location("required_gate", Path(__file__).with_name("required_gate.py"))
gate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gate)

PACKAGE_FLAGS = ("engine", "api", "web", "infra", "rules")


def needs(flags: dict[str, str], results: dict[str, str] | None = None) -> dict:
    """Build a `needs` object: changes outputs plus every gated job's result (default per flag)."""
    out = {"changes": {"result": "success", "outputs": dict(flags)}}
    for job, flag in gate.JOB_FLAGS.items():
        selected = flags.get(flag) == "true" or (job == "prod-web-e2e" and flags.get("api") == "true")
        out[job] = {"result": "success" if selected else "skipped"}
    out[gate.GUARD_JOB] = {"result": "success" if flags.get(gate.AREA_FLAG) == "true" else "skipped"}
    for job, result in (results or {}).items():
        out[job] = {"result": result}
    return out


def all_flags(value: str) -> dict[str, str]:
    return {gate.AREA_FLAG: value, **{f: value for f in PACKAGE_FLAGS}}


class JobFlagNames(unittest.TestCase):
    def test_every_gated_job_is_prod_prefixed(self):
        self.assertTrue(gate.JOB_FLAGS)
        for job in gate.JOB_FLAGS:
            self.assertTrue(job.startswith("prod-"), job)
        self.assertEqual(gate.GUARD_JOB, "prod-guards")

    def test_job_names_match_prd_rule_1_list(self):
        self.assertEqual(
            set(gate.JOB_FLAGS),
            {"prod-engine", "prod-api-unit", "prod-api-emulator", "prod-api-coverage", "prod-api-rules",
             "prod-api-image", "prod-web", "prod-web-e2e", "prod-infra"},
        )


class PullRequest(unittest.TestCase):
    def test_selected_jobs_succeeded_passes(self):
        flags = {gate.AREA_FLAG: "true", "engine": "true", "api": "false", "web": "false", "infra": "false",
                 "rules": "false"}
        self.assertEqual(gate.validate(needs(flags), "pull_request", 0), [])

    def test_nothing_selected_passes(self):
        self.assertEqual(gate.validate(needs(all_flags("false")), "pull_request", 0), [])

    def test_selected_job_failure_is_reported(self):
        flags = all_flags("true")
        errors = gate.validate(needs(flags, {"prod-web": "failure"}), "pull_request", 0)
        self.assertEqual(errors, ["prod-web: failure (selected=True)"])

    def test_selected_job_skipped_is_reported(self):
        flags = {gate.AREA_FLAG: "true", "engine": "true", "api": "false", "web": "false", "infra": "false",
                 "rules": "false"}
        errors = gate.validate(needs(flags, {"prod-engine": "skipped"}), "pull_request", 0)
        self.assertEqual(errors, ["prod-engine: skipped (selected=True)"])

    def test_unselected_job_that_ran_and_failed_is_reported(self):
        errors = gate.validate(needs(all_flags("false"), {"prod-infra": "failure"}), "pull_request", 0)
        self.assertEqual(errors, ["prod-infra: failure (selected=False)"])

    def test_web_e2e_is_selected_by_api(self):
        flags = {gate.AREA_FLAG: "true", "engine": "false", "api": "true", "web": "false", "infra": "false",
                 "rules": "false"}
        errors = gate.validate(needs(flags, {"prod-web-e2e": "skipped"}), "pull_request", 0)
        self.assertEqual(errors, ["prod-web-e2e: skipped (selected=True)"])

    def test_invalid_flag_is_reported(self):
        flags = all_flags("true")
        flags["web"] = ""
        self.assertIn("missing/invalid routing flag: web", gate.validate(needs(flags), "pull_request", 0))

    def test_changes_must_succeed(self):
        n = needs(all_flags("false"))
        n["changes"]["result"] = "failure"
        self.assertIn("changes must succeed", gate.validate(n, "pull_request", 0))

    def test_guards_selected_must_succeed(self):
        errors = gate.validate(needs(all_flags("true"), {gate.GUARD_JOB: "failure"}), "pull_request", 0)
        self.assertIn(f"{gate.GUARD_JOB}: failure (selected=True)", errors)

    def test_guards_skipped_when_area_untouched_passes(self):
        n = needs(all_flags("false"))
        self.assertEqual(n[gate.GUARD_JOB]["result"], "skipped")
        self.assertEqual(gate.validate(n, "pull_request", 0), [])

    def test_budget(self):
        self.assertEqual(gate.validate(needs(all_flags("false")), "pull_request", 290), [])
        self.assertTrue(gate.validate(needs(all_flags("false")), "pull_request", 291))


class MainPushAndCall(unittest.TestCase):
    def test_area_touched_forces_every_job(self):
        self.assertEqual(gate.validate(needs(all_flags("true")), "push", 0), [])

    def test_area_untouched_skips_everything_and_passes(self):
        self.assertEqual(gate.validate(needs(all_flags("false")), "push", 0), [])

    def test_area_touched_but_job_skipped_fails(self):
        errors = gate.validate(needs(all_flags("true"), {"prod-api-unit": "skipped"}), "push", 0)
        self.assertEqual(errors, ["prod-api-unit: skipped (selected=True)"])

    def test_mixed_flags_on_push_fail(self):
        flags = all_flags("true")
        flags["infra"] = "false"
        errors = gate.validate(needs(flags), "push", 0)
        self.assertIn("exact-candidate check must route every flag alike; infra=false but prod=true", errors)

    def test_workflow_call_is_not_pull_request(self):
        self.assertEqual(gate.validate(needs(all_flags("true")), "schedule", 0), [])


if __name__ == "__main__":
    unittest.main()
