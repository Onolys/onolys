"""Tests for required_gate.validate (prod-ci aggregate gate). Run:
python3 -m unittest discover -s scripts/ci/tests -p 'test_required_gate.py'
"""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_spec = importlib.util.spec_from_file_location("required_gate", Path(__file__).parent.parent / "required_gate.py")
gate = importlib.util.module_from_spec(_spec)
sys.modules["required_gate"] = gate  # dataclasses resolve their module by name
_spec.loader.exec_module(gate)

PACKAGE_FLAGS = ("engine", "api", "web", "infra", "rules")
EVAL_PACKAGE_FLAGS = ("eval-core", "eval-backend", "eval-web", "eval-infra")


def needs(flags: dict[str, str], results: dict[str, str] | None = None, pipeline: gate.Pipeline = gate.PROD) -> dict:
    """Build a `needs` object: changes outputs plus every gated job's result (default per flag)."""
    out = {"changes": {"result": "success", "outputs": dict(flags)}}
    for job, flag in pipeline.job_flags.items():
        selected = flags.get(flag) == "true" or flags.get(pipeline.extra_flags.get(job)) == "true"
        out[job] = {"result": "success" if selected else "skipped"}
    out[pipeline.guard_job] = {"result": "success" if flags.get(pipeline.area_flag) == "true" else "skipped"}
    for job, result in (results or {}).items():
        out[job] = {"result": result}
    return out


def all_flags(value: str) -> dict[str, str]:
    return {gate.PROD.area_flag: value, **{f: value for f in PACKAGE_FLAGS}}


def eval_flags(value: str) -> dict[str, str]:
    return {gate.EVAL.area_flag: value, **{f: value for f in EVAL_PACKAGE_FLAGS}}


class JobFlagNames(unittest.TestCase):
    def test_every_gated_job_is_prod_prefixed(self):
        self.assertTrue(gate.PROD.job_flags)
        for job in gate.PROD.job_flags:
            self.assertTrue(job.startswith("prod-"), job)
        self.assertEqual(gate.PROD.guard_job, "prod-guards")

    def test_job_names_match_prd_rule_1_list(self):
        self.assertEqual(
            set(gate.PROD.job_flags),
            {"prod-engine", "prod-api-unit", "prod-api-emulator", "prod-api-coverage", "prod-api-rules",
             "prod-api-image-build", "prod-api-image", "prod-web", "prod-web-e2e", "prod-infra"},
        )


class PullRequest(unittest.TestCase):
    def test_selected_jobs_succeeded_passes(self):
        flags = {gate.PROD.area_flag: "true", "engine": "true", "api": "false", "web": "false", "infra": "false",
                 "rules": "false"}
        self.assertEqual(gate.validate(needs(flags), "pull_request", 0, gate.PROD), [])

    def test_nothing_selected_passes(self):
        self.assertEqual(gate.validate(needs(all_flags("false")), "pull_request", 0, gate.PROD), [])

    def test_selected_job_failure_is_reported(self):
        flags = all_flags("true")
        errors = gate.validate(needs(flags, {"prod-web": "failure"}), "pull_request", 0, gate.PROD)
        self.assertEqual(errors, ["prod-web: failure (selected=True)"])

    def test_selected_job_skipped_is_reported(self):
        flags = {gate.PROD.area_flag: "true", "engine": "true", "api": "false", "web": "false", "infra": "false",
                 "rules": "false"}
        errors = gate.validate(needs(flags, {"prod-engine": "skipped"}), "pull_request", 0, gate.PROD)
        self.assertEqual(errors, ["prod-engine: skipped (selected=True)"])

    def test_unselected_job_that_ran_and_failed_is_reported(self):
        errors = gate.validate(needs(all_flags("false"), {"prod-infra": "failure"}), "pull_request", 0, gate.PROD)
        self.assertEqual(errors, ["prod-infra: failure (selected=False)"])

    def test_web_e2e_is_selected_by_api(self):
        flags = {gate.PROD.area_flag: "true", "engine": "false", "api": "true", "web": "false", "infra": "false",
                 "rules": "false"}
        errors = gate.validate(needs(flags, {"prod-web-e2e": "skipped"}), "pull_request", 0, gate.PROD)
        self.assertEqual(errors, ["prod-web-e2e: skipped (selected=True)"])

    def test_invalid_flag_is_reported(self):
        flags = all_flags("true")
        flags["web"] = ""
        self.assertIn("missing/invalid routing flag: web", gate.validate(needs(flags), "pull_request", 0, gate.PROD))

    def test_changes_must_succeed(self):
        n = needs(all_flags("false"))
        n["changes"]["result"] = "failure"
        self.assertIn("changes must succeed", gate.validate(n, "pull_request", 0, gate.PROD))

    def test_guards_selected_must_succeed(self):
        errors = gate.validate(needs(all_flags("true"), {gate.PROD.guard_job: "failure"}), "pull_request", 0, gate.PROD)
        self.assertIn(f"{gate.PROD.guard_job}: failure (selected=True)", errors)

    def test_guards_skipped_when_area_untouched_passes(self):
        n = needs(all_flags("false"))
        self.assertEqual(n[gate.PROD.guard_job]["result"], "skipped")
        self.assertEqual(gate.validate(n, "pull_request", 0, gate.PROD), [])

    def test_budget(self):
        self.assertEqual(gate.validate(needs(all_flags("false")), "pull_request", 290, gate.PROD), [])
        self.assertTrue(gate.validate(needs(all_flags("false")), "pull_request", 291, gate.PROD))


class MainPushAndCall(unittest.TestCase):
    def test_area_touched_forces_every_job(self):
        self.assertEqual(gate.validate(needs(all_flags("true")), "push", 0, gate.PROD), [])

    def test_area_untouched_skips_everything_and_passes(self):
        self.assertEqual(gate.validate(needs(all_flags("false")), "push", 0, gate.PROD), [])

    def test_area_touched_but_job_skipped_fails(self):
        errors = gate.validate(needs(all_flags("true"), {"prod-api-unit": "skipped"}), "push", 0, gate.PROD)
        self.assertEqual(errors, ["prod-api-unit: skipped (selected=True)"])

    def test_mixed_flags_on_push_fail(self):
        flags = all_flags("true")
        flags["infra"] = "false"
        errors = gate.validate(needs(flags), "push", 0, gate.PROD)
        self.assertIn("exact-candidate check must route every flag alike; infra=false but prod=true", errors)

    def test_workflow_call_is_not_pull_request(self):
        self.assertEqual(gate.validate(needs(all_flags("true")), "schedule", 0, gate.PROD), [])


class EvalPipeline(unittest.TestCase):
    def test_every_gated_job_is_eval_prefixed(self):
        self.assertTrue(all(job.startswith("eval-") for job in gate.EVAL.job_flags))
        self.assertEqual(gate.EVAL.guard_job, "eval-guards")

    def test_job_names_match_prd_rule_1_list(self):
        self.assertEqual(
            set(gate.EVAL.job_flags),
            {
                "eval-infra", "eval-core", "eval-backend", "eval-backend-emulators",
                "eval-image", "eval-web", "eval-api-contract",
            },
        )

    def test_nothing_selected_passes(self):
        self.assertEqual(gate.validate(needs(eval_flags("false"), pipeline=gate.EVAL), "pull_request", 0, gate.EVAL), [])

    def test_web_only_pr_runs_web_contract_and_guards(self):
        flags = {**eval_flags("false"), "eval": "true", "eval-web": "true"}
        self.assertEqual(gate.validate(needs(flags, pipeline=gate.EVAL), "pull_request", 0, gate.EVAL), [])
        errors = gate.validate(needs(flags, {"eval-web": "skipped"}, gate.EVAL), "pull_request", 0, gate.EVAL)
        self.assertEqual(errors, ["eval-web: skipped (selected=True)"])

    def test_missing_contract_check_fails_web_and_backend_prs(self):
        for package in ("eval-web", "eval-backend"):
            with self.subTest(package=package):
                flags = {**eval_flags("false"), "eval": "true", package: "true"}
                errors = gate.validate(
                    needs(flags, {"eval-api-contract": "skipped"}, gate.EVAL),
                    "pull_request", 0, gate.EVAL,
                )
                self.assertEqual(errors, ["eval-api-contract: skipped (selected=True)"])

    def test_failed_emulator_shard_aggregate_is_reported(self):
        errors = gate.validate(needs(eval_flags("true"), {"eval-backend-emulators": "failure"}, gate.EVAL), "push", 0, gate.EVAL)
        self.assertEqual(errors, ["eval-backend-emulators: failure (selected=True)"])

    def test_mixed_flags_on_push_fail(self):
        flags = eval_flags("true")
        flags["eval-core"] = "false"
        errors = gate.validate(needs(flags, pipeline=gate.EVAL), "push", 0, gate.EVAL)
        self.assertIn("exact-candidate check must route every flag alike; eval-core=false but eval=true", errors)

    def test_no_pr_time_budget(self):
        self.assertEqual(gate.validate(needs(eval_flags("false"), pipeline=gate.EVAL), "pull_request", 10_000, gate.EVAL), [])
        self.assertTrue(gate.validate(needs(all_flags("false")), "pull_request", 10_000, gate.PROD))


if __name__ == "__main__":
    unittest.main()
