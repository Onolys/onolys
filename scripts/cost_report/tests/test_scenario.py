import _paths  # noqa: F401
import unittest

import scenario

MEASURED = {
    "3": {"usd_per_audio_min": 0.02, "usd_per_interview_min": 0.05, "usd_per_run": 0.10},
    "5": {"fixed_usd_per_month": 90.0},
}


class ParseTest(unittest.TestCase):
    def test_parse_full(self):
        s = scenario.parse_scenario("users=50,sessions=20,interviews=10,margin=70,audio_min=15,interview_min=8")
        self.assertEqual(s, {"users": 50, "sessions": 20, "interviews": 10, "margin": 70,
                             "audio_min": 15, "interview_min": 8})

    def test_optional_default(self):
        s = scenario.parse_scenario("users=5,sessions=3")
        self.assertEqual(s["interviews"], 0)
        self.assertIsNone(s["margin"])

    def test_interviews_over_sessions_rejected(self):
        with self.assertRaisesRegex(scenario.ScenarioError, "interviews .* sessions"):
            scenario.parse_scenario("users=5,sessions=3,interviews=4")

    def test_unknown_key_rejected(self):
        with self.assertRaisesRegex(scenario.ScenarioError, "unknown key.*foo"):
            scenario.parse_scenario("users=5,sessions=3,foo=1")

    def test_bad_values_rejected(self):
        for bad in ("users=5", "users=x,sessions=1", "users=5,sessions=3,margin=100",
                    "users=-1,sessions=1", "users=5,sessions=3,users=6", "users5"):
            with self.assertRaises(scenario.ScenarioError, msg=bad):
                scenario.parse_scenario(bad)


class BuildTest(unittest.TestCase):
    def build(self, text="users=50,sessions=20,interviews=10,margin=70", measured=MEASURED):
        return scenario.build(measured, [text])

    def test_cost_price_and_worst_case(self):
        row = self.build()["scenarios"][0]
        # 10 upload sessions: 20*0.02+0.10 = 0.50 each; 10 interviews: 10*0.05+0.10 = 0.60 each
        self.assertAlmostEqual(row["per_user_month"]["upload"]["usd"], 5.0)
        self.assertAlmostEqual(row["per_user_month"]["interview"]["usd"], 6.0)
        self.assertAlmostEqual(row["variable_usd"], 550.0)
        self.assertAlmostEqual(row["fixed_usd"], 90.0)
        self.assertAlmostEqual(row["cost_usd"], 640.0)
        self.assertAlmostEqual(row["price_usd"], 640.0 / 0.3)
        w = row["worst_case"]
        self.assertEqual((w["session_cap_day"], w["ai_cap_day"]), (10, 5))
        # per day: 10 uploads (20 min audio + run) + 5 interviews (10 min + run) = 5.0 + 3.0
        self.assertAlmostEqual(w["per_user_day_usd"], 10 * (20 * 0.02 + 0.10) + 5 * (10 * 0.05 + 0.10))
        self.assertAlmostEqual(w["per_user_day_usd"], 8.0)
        self.assertAlmostEqual(w["per_user_month_usd"], 8.0 * scenario.MONTH_DAYS)
        self.assertAlmostEqual(w["variable_usd"], 50 * 8.0 * scenario.MONTH_DAYS)
        self.assertAlmostEqual(w["cost_usd"], w["variable_usd"] + 90.0)
        self.assertAlmostEqual(w["price_usd"], w["cost_usd"] / 0.3)

    def test_interviews_separate_input_with_own_minutes(self):
        a = self.build("users=1,sessions=2,interviews=1,interview_min=20")["scenarios"][0]
        self.assertAlmostEqual(a["per_user_month"]["interview"]["minutes"], 20)
        self.assertAlmostEqual(a["per_user_month"]["interview"]["usd"], 20 * 0.05 + 0.10)
        self.assertEqual(a["per_user_month"]["upload"]["count"], 1)  # interviews counted inside sessions

    def test_design_beside_measured(self):
        out = self.build()
        d = out["design"]
        self.assertEqual(d["audio_min"], 20)
        self.assertEqual(d["interview_min"], 10)
        self.assertEqual((d["input_tokens"], d["output_tokens"]), (40000, 4000))
        self.assertAlmostEqual(d["llm_usd_per_run"], 0.12)
        self.assertEqual((d["caps"]["session_cap_day"], d["caps"]["ai_cap_day"]), (10, 5))
        m = {r["name"]: r for r in out["comparison"]}
        self.assertEqual(m["usd_per_run"]["measured"], 0.10)
        self.assertAlmostEqual(m["usd_per_run"]["design"], 0.12)
        self.assertEqual(m["usd_per_audio_min"]["measured"], 0.02)

    def test_label_measured_vs_design_fallback(self):
        row = self.build()["scenarios"][0]
        self.assertEqual(row["sources"]["usd_per_run"], "measured")
        row = scenario.build({"3": {"usd_per_run": None}, "5": None}, ["users=2,sessions=1,margin=50"])["scenarios"][0]
        self.assertEqual(row["sources"]["usd_per_run"], "design estimate")
        self.assertEqual(row["sources"]["usd_per_audio_min"], "unpriced")
        self.assertAlmostEqual(row["variable_usd"], 2 * 0.12)
        self.assertIsNone(row["fixed_usd"])
        self.assertAlmostEqual(row["price_usd"], 2 * 0.12 / 0.5)

    def test_no_margin_no_price(self):
        row = self.build("users=2,sessions=1")["scenarios"][0]
        self.assertIsNone(row["price_usd"])


if __name__ == "__main__":
    unittest.main()
