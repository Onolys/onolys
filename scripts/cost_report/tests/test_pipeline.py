import _paths  # noqa: F401
import unittest
from datetime import date

import categories
import pipeline

START, END = date(2026, 11, 1), date(2026, 11, 8)


class BillingGlueTests(unittest.TestCase):
    def test_ok_rows_pass_through_with_signed_credits_and_day_filter(self):
        fetched = {"status": "ok", "table": "t", "coverage": {}, "rows": [
            {"day": "2026-11-02", "service": "Cloud Run", "sku": "cpu", "cost_type": "regular",
             "unit": "s", "quantity": 5, "cost": 2.0, "credits": 0.5},
            {"day": "2026-10-30", "service": "Cloud Run", "sku": "cpu", "cost_type": "regular",
             "unit": "s", "quantity": 1, "cost": 9.0, "credits": 0}]}
        rows = pipeline.billing_rows(fetched, START, END)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["credits"], -0.5)
        self.assertEqual(rows[0]["cost_type"], "usage")

    def test_cost_type_mapping(self):
        for raw, want in (("regular", "usage"), ("tax", "tax"), ("adjustment", "adjustment"),
                          ("rounding_error", "rounding_error")):
            r = {"day": "2026-11-02", "service": "s", "sku": "k", "cost_type": raw, "unit": "u",
                 "quantity": 1, "cost": 1, "credits": 0}
            got = pipeline.billing_rows({"status": "ok", "rows": [r]}, START, END)
            self.assertEqual(got[0]["cost_type"], want)

    def test_missing_or_empty_is_none(self):
        self.assertIsNone(pipeline.billing_rows({"status": "no_table", "rows": []}, START, END))
        self.assertIsNone(pipeline.billing_rows({"status": "empty", "rows": []}, START, END))
        self.assertIsNone(pipeline.billing_rows({"status": "ok", "rows": []}, START, END))

    def test_unmapped_skus(self):
        rules = categories.load_rules()
        rows = [{"service": "Weird Svc", "sku": "Mystery", "cost": 3.0, "cost_type": "usage"},
                {"service": "Weird Svc", "sku": "Mystery", "cost": 1.0, "cost_type": "usage"},
                {"service": "Weird Svc", "sku": "Tax", "cost": 1.0, "cost_type": "tax"}]
        got = pipeline.unmapped_skus(rows, rules)
        self.assertEqual(got, [("Weird Svc", "Mystery", 4.0)])


ANTH = {"provider": "anthropic", "status": "ok",
        "costs": [{"day": "2026-11-02", "workspace_id": "wp", "description": "x", "model": "claude-a", "cost_usd": 2.0},
                  {"day": "2026-11-02", "workspace_id": "wo", "description": "x", "model": "claude-a", "cost_usd": 5.0}],
        "usage": [{"day": "2026-11-02", "workspace_id": "wp", "model": "claude-a", "input_tokens": 10,
                   "cache_creation_tokens": 5, "cache_read_tokens": 20, "output_tokens": 7}]}
OAI = {"provider": "openai", "status": "ok",
       "costs": [{"day": "2026-11-02", "project_id": "pp", "line_item": "gpt-x, input", "cost_usd": 1.5}]}
CFGS = {"prod": {"anthropic_workspace_ids": ["wp"], "openai_project_ids": ["pp"]},
        "staging": {"anthropic_workspace_ids": ["ws"], "openai_project_ids": []}}


class ProviderGlueTests(unittest.TestCase):
    def test_split_by_env_and_unassigned(self):
        rows, notes = pipeline.provider_rows([ANTH, OAI], CFGS)
        prod = rows["prod"]
        a = [r for r in prod if r["provider"] == "anthropic"][0]
        self.assertEqual((a["model"], a["cost"], a["input_tokens"], a["output_tokens"]), ("claude-a", 2.0, 35, 7))
        self.assertEqual([r["provider"] for r in prod], ["anthropic", "openai"])
        self.assertEqual(rows["staging"], [])
        self.assertEqual(sum(r["cost"] for r in rows["unassigned"]), 5.0)
        self.assertTrue(any("unmapped" in n and "5.00" in n for n in notes))

    def test_all_skipped_gives_none(self):
        sk = [{"provider": "anthropic", "status": "skipped", "reason": "no key"},
              {"provider": "openai", "status": "skipped", "reason": "no key"}]
        rows, notes = pipeline.provider_rows(sk, CFGS)
        self.assertIsNone(rows)
        self.assertTrue(any("anthropic" in n and "no key" in n for n in notes))

    def test_partial_skip_flagged(self):
        rows, notes = pipeline.provider_rows([ANTH, {"provider": "openai", "status": "skipped",
                                                    "reason": "no key"}], CFGS)
        self.assertEqual([r["provider"] for r in rows["prod"]], ["anthropic"])
        self.assertTrue(any("openai" in n and "layers 2-7" in n for n in notes))


class UsageGlueTests(unittest.TestCase):
    def raw(self):
        return {"users_total": 9, "usage_counters": [], "sessions": [
            {"id": "s1", "uid": "u1", "state": "x", "created_at": "2026-11-02T10:00:00+00:00",
             "updated_at": "", "latest_report_version": 2, "interview_id": None,
             "transcribe_started": "2026-11-02T10:01:00+00:00",
             "runs": [{"status": "done", "usage": {"input_tokens": 5, "output_tokens": 2, "cost_usd": 0.1}},
                      {"status": "failed", "usage": None}],
             "recordings": [{"duration_ms": 60000}]},
            {"id": "s2", "uid": "u1", "state": "x", "created_at": "2026-11-03T10:00:00+00:00",
             "updated_at": "", "latest_report_version": None, "interview_id": "i1",
             "transcribe_started": "2026-10-01T10:00:00+00:00", "runs": [], "recordings": [{"duration_ms": 5}]},
            {"id": "old", "uid": "u9", "state": "x", "created_at": "2026-10-01T10:00:00+00:00",
             "updated_at": "", "latest_report_version": 1, "interview_id": None,
             "transcribe_started": None, "runs": [], "recordings": []}],
            "interviews": [{"uid": "u2", "state": "x", "created_at": "2026-11-03T10:00:00+00:00",
                            "duration_s": 120, "session_id": "s2", "refunded": False},
                           {"uid": "u3", "state": "x", "created_at": "2026-11-04T10:00:00+00:00",
                            "duration_s": 30, "session_id": None, "refunded": False}]}

    def test_shapes(self):
        u = pipeline.usage_inputs(self.raw(), START, END)
        self.assertEqual(u["users_total"], 9)
        self.assertEqual(u["users_active"], 3)  # u1, u2, u3; u9 is out of window
        self.assertEqual(u["sessions"], [{"id": "s1", "completed": True}, {"id": "s2", "completed": False}])
        self.assertEqual(u["runs"][0], {"session_id": "s1", "status": "done", "cost_usd": 0.1,
                                        "input_tokens": 5, "output_tokens": 2})
        self.assertEqual(u["runs"][1], {"session_id": "s1", "status": "failed", "cost_usd": None,
                                        "input_tokens": 0, "output_tokens": 0})
        self.assertEqual([r["in_window"] for r in u["recordings"]], [True, False])
        self.assertEqual(u["interviews"], [{"session_id": "s2", "duration_s": 120},
                                           {"session_id": None, "duration_s": 30}])

    def test_counters_summed_for_days_in_window(self):
        raw = {**self.raw(), "usage_counters": [{"date": "2026-11-02", "runs": 3, "interviews": 1},
                                                {"date": "2026-11-05", "runs": 2, "interviews": None},
                                                {"date": "2026-11-08", "runs": 7, "interviews": 0},
                                                {"date": "2026-10-30", "runs": 9, "interviews": 0}]}
        u = pipeline.usage_inputs(raw, START, END)
        self.assertEqual((u["counter_runs"], u["counter_interviews"]), (5, 1))

    def test_run_units_match_counter_semantics(self):
        def run(**kw):
            return {"status": "done", "usage": None, "counted": True, "units": 1, "unit_kept": None,
                    "cap_date": "2026-11-02", **kw}
        raw = self.raw()
        raw["sessions"][0]["runs"] = [run(units=3), run(counted=False), run(unit_kept=False),
                                      run(unit_kept=True, units=2), run(cap_date="2026-11-09"), run(cap_date=None)]
        # older session (created before the window) with a run reserved inside it still counts
        raw["sessions"][2]["runs"] = [run(cap_date="2026-11-04")]
        self.assertEqual(pipeline.usage_inputs(raw, START, END)["run_units"], 3 + 2 + 1 + 1)  # cap_date None -> created day

    def test_interview_units_skip_refunded_and_other_days(self):
        raw = self.raw()
        raw["interviews"] = [{"uid": "a", "created_at": "2026-11-03T10:00:00+00:00", "reservation_date": "2026-11-03",
                              "refunded": False},
                             {"uid": "b", "created_at": "2026-11-03T10:00:00+00:00", "reservation_date": "2026-11-03",
                              "refunded": True},
                             {"uid": "c", "created_at": "2026-11-09T10:00:00+00:00", "reservation_date": "2026-11-09",
                              "refunded": False}]
        self.assertEqual(pipeline.usage_inputs(raw, START, END)["interview_units"], 1)

    def test_no_uids_in_output(self):
        self.assertNotIn("uid", repr(pipeline.usage_inputs(self.raw(), START, END)))


class EvalGlueTests(unittest.TestCase):
    def test_cells(self):
        raw = {"cells": [{"eval_run_id": "r1", "status": "ok", "ended": "x", "usage": {"input_tokens": 4, "output_tokens": 3},
                          "usage_cost_usd": 0.2, "usage_unpriced": False, "model": "m"}]}
        self.assertEqual(pipeline.eval_cells(raw), [{"eval_run_id": "r1", "model": "m", "cost_usd": 0.2,
                                                    "input_tokens": 4, "output_tokens": 3, "transcripts": 1}])


if __name__ == "__main__":
    unittest.main()
