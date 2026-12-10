import _paths  # noqa: F401
import json
import unittest
from types import SimpleNamespace

import layers

WIN = SimpleNamespace(days=30)
SESS = [
    {"id": "sid-a", "completed": True},
    {"id": "sid-b", "completed": True},
    {"id": "sid-c", "completed": False},
    {"id": "sid-iv", "completed": True},
]
RUNS = [
    {"session_id": "sid-a", "status": "completed", "cost_usd": 0.10, "input_tokens": 1000, "output_tokens": 100},
    {"session_id": "sid-b", "status": "completed", "cost_usd": 0.30, "input_tokens": 3000, "output_tokens": 300},
    {"session_id": "sid-c", "status": "failed", "cost_usd": 0.20, "input_tokens": 2000, "output_tokens": 0},
    {"session_id": "sid-iv", "status": "completed", "cost_usd": 0.10, "input_tokens": 600, "output_tokens": 0},
]
RECS = [{"session_id": "sid-a", "duration_ms": 60000}, {"session_id": "sid-b", "duration_ms": 180000}]
IVS = [{"session_id": "sid-iv", "duration_s": 120}, {"session_id": None, "duration_s": 60}]
BILL = [
    {"service": "Anthropic", "sku": "x", "quantity": 1, "unit": "req", "cost": 1.0, "credits": -0.2},
    {"service": "Speech-to-Text", "sku": "chirp", "quantity": 4, "unit": "min", "cost": 0.8, "credits": 0},
    {"service": "Vertex AI", "sku": "Live audio", "quantity": 3, "unit": "min", "cost": 0.6, "credits": 0},
    {"service": "Cloud Run", "sku": "cpu", "quantity": 1, "unit": "h", "cost": 3.0, "credits": 0},
    {"service": "Weird Thing", "sku": "q", "quantity": 1, "unit": "x", "cost": 0.0, "credits": 0},
    {"service": "Tax", "sku": "", "cost": 0.5, "credits": 0, "cost_type": "tax"},
]


def usage(active=10):
    return {"users_total": 20, "users_active": active, "sessions": SESS, "runs": RUNS, "recordings": RECS, "interviews": IVS}


def srcs(bill=BILL, prov=(), use=None, cells=()):
    return {
        "billing": lambda e, w: list(bill),
        "providers": lambda e, w: None if prov is None else list(prov),
        "usage": lambda e, w: use or usage(),
        "eval_usage": lambda e, w: list(cells),
    }


class LayerTests(unittest.TestCase):
    def build(self, window=WIN, **kw):
        net = kw.pop("net", False)
        return layers.run(srcs(**kw), {"env": "prod", "net": net}, window)

    def test_layer1_counts_interviews(self):
        l1 = self.build()["layers"]["1"]
        self.assertEqual((l1["sessions_started"], l1["sessions_completed"], l1["sessions_failed"]), (4, 3, 1))
        self.assertEqual(l1["failed_runs"], 1)
        self.assertEqual(l1["interviews"], {"count": 2, "linked": 1, "orphan": 1})
        self.assertAlmostEqual(l1["interview_minutes"], 3)
        self.assertAlmostEqual(l1["audio_minutes"], 4)

    def test_layer2_gross_net_apart_other(self):
        r = self.build()
        l2 = r["layers"]["2"]
        self.assertAlmostEqual(l2["gross"], 5.4)
        self.assertAlmostEqual(l2["credits"], -0.2)
        self.assertAlmostEqual(l2["net"], 5.2)
        self.assertEqual(l2["apart"], {"tax": 0.5})
        self.assertAlmostEqual(l2["category_totals"]["voice"], 0.6)
        self.assertEqual(r["layers"]["2"]["other"], 0.0)
        n = self.build(net=True)["layers"]["2"]
        self.assertAlmostEqual(n["category_totals"]["llm"], 0.8)
        self.assertAlmostEqual(n["headline"], 5.2)

    def test_layer7_scenario_uses_measured_units(self):
        r = layers.run(srcs(), {"env": "prod", "scenarios": ["users=50,sessions=20,interviews=10,margin=70"]}, WIN)
        l7 = r["layers"]["7"]
        self.assertEqual(len(l7["scenarios"]), 1)
        self.assertEqual(l7["scenarios"][0]["sources"]["usd_per_run"], "measured")
        l3 = r["layers"]["3"]
        run, a, iv = l3["usd_per_run"], l3["usd_per_audio_min"], l3["usd_per_interview_min"] or 0.0
        self.assertAlmostEqual(l7["scenarios"][0]["worst_case"]["per_user_month_usd"],
                               10 * (20 * a + run) + 5 * (10 * iv + run))
        self.assertEqual(self.build()["layers"]["7"]["scenarios"], [])

    def test_layer1_counter_gap_compares_units_not_run_docs(self):
        # 10 counted units vs 6 kept units still in Firestore: the gap is 4, whatever len(runs) is
        u = {**usage(), "counter_runs": 10, "run_units": 6, "counter_interviews": 5, "interview_units": 3}
        l1 = self.build(use=u)["layers"]["1"]
        self.assertEqual((l1["counter_runs"], l1["run_units"], l1["runs_missing"]), (10, 6, 4))
        self.assertEqual((l1["counter_interviews"], l1["interview_units"], l1["interviews_missing"]), (5, 3, 2))
        l1 = self.build()["layers"]["1"]
        for k in ("counter_runs", "runs_missing", "counter_interviews", "interviews_missing"):
            self.assertIsNone(l1[k])

    def test_layer3_unit_costs(self):
        l3 = self.build()["layers"]["3"]
        self.assertAlmostEqual(l3["usd_per_audio_min"], 0.2)
        self.assertAlmostEqual(l3["usd_per_interview_min"], 0.2)
        self.assertAlmostEqual(l3["usd_per_run"], 0.25)
        self.assertAlmostEqual(l3["usd_per_interview"], 0.3)
        self.assertAlmostEqual(l3["usd_per_million_tokens"], 1.0 / 7000 * 1e6)

    def test_layer4_both_denominators_and_lines(self):
        l4 = self.build()["layers"]["4"]
        a = l4["rows"]["all"]
        self.assertAlmostEqual(a["variable"], 2.4)
        self.assertAlmostEqual(a["per_completed"], 0.8)
        self.assertAlmostEqual(a["per_attempted"], 0.6)
        self.assertAlmostEqual(a["per_completed_with_fixed"], (2.4 + 3.0) / 3)
        self.assertEqual(l4["rows"]["interview"]["started"], 1)
        self.assertEqual(l4["failed_runs"]["count"], 1)
        self.assertEqual(l4["orphan_interviews"]["count"], 1)
        self.assertGreater(l4["orphan_loaded"], 0)
        self.assertEqual(l4["interviews"]["count"], 2)

    def test_layer5_monthly_normalization(self):
        l5 = self.build(window=SimpleNamespace(days=15))["layers"]["5"]
        k = (365.25 / 12) / 15
        self.assertAlmostEqual(l5["variable"]["window"], 0.24)
        self.assertAlmostEqual(l5["variable"]["monthly"], 0.24 * k)
        self.assertAlmostEqual(l5["fixed_usd_per_month"], 3.0 * k)
        self.assertAlmostEqual(l5["interviews"]["count"]["window"], 0.2)
        self.assertAlmostEqual(l5["interviews"]["minutes"]["window"], 0.3)

    def test_layer6_fixed_and_interviews(self):
        l6 = self.build()["layers"]["6"]
        self.assertEqual([s["service"] for s in l6["services"]], ["Cloud Run", "Weird Thing"])
        self.assertEqual(l6["interviews"]["count"], 2)

    def test_layer7_privacy(self):
        r = self.build()
        self.assertIn("design", r["layers"]["7"])
        text = json.dumps(r)
        for ident in ("sid-a", "sid-iv", "sid-c"):
            self.assertNotIn(ident, text)

    def test_reconciliation(self):
        r = self.build()
        self.assertEqual(r["reconciliation"]["billed"], r["reconciliation"]["attributed"])

    def test_empty_billing(self):
        r = self.build(bill=[])
        self.assertTrue(r["billing_empty"])
        self.assertIsNone(r["layers"]["2"])
        self.assertIsNotNone(r["layers"]["1"])

    def test_missing_providers_add_no_note_here(self):
        # pipeline.provider_rows owns the per-provider "skipped" notes
        self.assertEqual(self.build(prov=None)["notes"], [])

    def warns(self, **kw):
        return " | ".join(self.build(**kw)["warnings"])

    def test_warning_other(self):
        bill = BILL + [{"service": "Mystery", "sku": "z", "cost": 1.0, "credits": 0}]
        self.assertIn("`other`", self.warns(bill=bill))
        self.assertNotIn("`other`", self.warns())

    def test_warning_ratio(self):
        prov = [{"provider": "anthropic", "model": "m", "cost": 50.0, "input_tokens": 1, "output_tokens": 1}]
        self.assertIn("differ by more than 10x", self.warns(prov=prov))
        ok = [{"provider": "anthropic", "model": "m", "cost": 0.7, "input_tokens": 1, "output_tokens": 1}]
        self.assertNotIn("differ by more", self.warns(prov=ok))

    def test_warning_few_users(self):
        w = " | ".join(self.build(use=usage(active=3))["warnings"])
        self.assertIn("n=3: averages are near-individual, do not share", w)
        self.assertNotIn("near-individual", self.warns())

    def test_warning_short_window_and_pacific(self):
        self.assertIn("monthly figures overstate", self.warns(window=SimpleNamespace(days=7)))
        self.assertNotIn("monthly figures overstate", self.warns())
        self.assertIn("Pacific", self.warns())

    def test_eval_view_ratio_no_scaling(self):
        cells = [
            {"eval_run_id": "r1", "model": "m1", "cost_usd": 0.5, "input_tokens": 100, "output_tokens": 100, "transcripts": 2},
            {"eval_run_id": "r2", "model": "m2", "cost_usd": 0.5, "input_tokens": 100, "output_tokens": 100, "transcripts": 2},
        ]
        r = layers.run(srcs(cells=cells), {"env": "eval"}, WIN)
        v = r["eval_view"]
        self.assertEqual(v["estimate_usd"], 1.0)
        self.assertAlmostEqual(v["billed_usd"], 1.0)
        self.assertAlmostEqual(v["ratio"], 1.0)
        self.assertEqual(v["eval_runs"], 2)
        self.assertAlmostEqual(v["usd_per_transcript"]["estimate"], 0.25)
        self.assertEqual({m["model"]: m["estimate_usd"] for m in v["per_model"]}, {"m1": 0.5, "m2": 0.5})
        self.assertIsNone(r["layers"]["4"])
        self.assertEqual(r["layers"]["1"]["transcripts"], 4)

    def test_no_cloud_imports(self):
        import sys
        self.assertNotIn("httpx", sys.modules)


if __name__ == "__main__":
    unittest.main()
