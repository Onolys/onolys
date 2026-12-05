import _paths  # noqa: F401
import unittest

import attribution

SESS = [
    {"id": "a", "completed": True},
    {"id": "b", "completed": True},
    {"id": "c", "completed": False},  # failed, never published
    {"id": "iv1", "completed": True},  # session created by an interview
]
RUNS = [
    {"session_id": "a", "status": "completed", "cost_usd": 0.10, "input_tokens": 1000, "output_tokens": 100},
    {"session_id": "b", "status": "completed", "cost_usd": 0.30, "input_tokens": 3000, "output_tokens": 300},
    {"session_id": "c", "status": "failed", "cost_usd": 0.20, "input_tokens": 2000, "output_tokens": 0},
    {"session_id": "iv1", "status": "completed", "cost_usd": None, "input_tokens": 600, "output_tokens": 0},
]
RECS = [
    {"session_id": "a", "duration_ms": 60000},
    {"session_id": "b", "duration_ms": 180000},
    {"session_id": "c", "duration_ms": 60000, "in_window": False},
]
IVS = [
    {"session_id": "iv1", "duration_s": 120},
    {"session_id": None, "duration_s": 60},
]
BILLED = {"llm": 1.37, "stt": 0.97, "voice": 0.55}


def cents(x):
    return round(x * 100)


class AttributionTest(unittest.TestCase):
    def run_all(self, **kw):
        args = {"sessions": SESS, "runs": RUNS, "recordings": RECS, "interviews": IVS, "billed": BILLED}
        args.update(kw)
        return attribution.attribute(**args)

    def assert_conserved(self, res):
        for p in attribution.POOLS:
            self.assertEqual(cents(res["attributed"][p]), cents(res["billed"][p]), p)
            per = sum(cents(v[p]) for v in res["per_session"].values()) + cents(res["orphan"][p])
            self.assertEqual(per, cents(res["billed"][p]), p)

    def test_sums_equal_billed_to_the_cent(self):
        res = self.run_all()
        self.assert_conserved(res)
        self.assertEqual(cents(res["rows"]["all"]["variable"]), cents(sum(BILLED.values())))

    def test_odd_cents_remainder_is_deterministic(self):
        runs = [{"session_id": s, "status": "completed", "cost_usd": 1.0} for s in "abc"]
        sess = [{"id": s, "completed": True} for s in "abc"]
        r1 = self.run_all(sessions=sess, runs=runs, recordings=[], interviews=[], billed={"llm": 0.10})
        r2 = self.run_all(sessions=sess, runs=runs, recordings=[], interviews=[], billed={"llm": 0.10})
        self.assertEqual(r1["per_session"], r2["per_session"])
        self.assertEqual([cents(r1["per_session"][s]["llm"]) for s in "abc"], [4, 3, 3])
        self.assert_conserved(r1)

    def test_zero_usage_billed_lands_in_orphan_and_conserves(self):
        res = self.run_all(sessions=[], runs=[], recordings=[], interviews=[])
        self.assert_conserved(res)
        self.assertEqual(cents(res["orphan"]["total"]), cents(sum(BILLED.values())))
        self.assertIsNone(res["rows"]["all"]["per_completed"])
        self.assertIsNone(res["rows"]["all"]["per_attempted"])
        self.assertIsNone(res["scale"]["llm"])

    def test_zero_billed_attributes_zero(self):
        res = self.run_all(billed={})
        self.assertEqual(res["rows"]["all"]["variable"], 0)
        self.assert_conserved(res)

    def test_unpriced_run_weighted_by_tokens_scaled_to_priced(self):
        # priced: $0.60 over 6600 weighted tokens... unpriced 600 tokens ~ same $/token
        res = self.run_all(billed={"llm": 1.0})
        a = res["per_session"]
        priced_rate = (0.10 + 0.30 + 0.20) / (1500 + 4500 + 2000)
        expected_iv = 600 * priced_rate
        share = expected_iv / (0.60 + expected_iv)
        self.assertAlmostEqual(a["iv1"]["llm"], share, delta=0.01)
        self.assertGreater(a["iv1"]["llm"], 0)

    def test_all_unpriced_runs_split_by_tokens(self):
        runs = [
            {"session_id": "a", "status": "completed", "input_tokens": 100, "output_tokens": 0},
            {"session_id": "b", "status": "completed", "input_tokens": 300, "output_tokens": 0},
        ]
        res = self.run_all(runs=runs, billed={"llm": 1.0})
        self.assertEqual(cents(res["per_session"]["a"]["llm"]), 25)
        self.assertEqual(cents(res["per_session"]["b"]["llm"]), 75)

    def test_failed_runs_own_line_and_in_totals_under_both_denominators(self):
        res = self.run_all()
        failed = res["failed_runs"]
        self.assertEqual(failed["count"], 1)
        self.assertGreater(failed["usd"], 0)
        self.assertEqual(cents(failed["usd"]), cents(res["per_session"]["c"]["llm"]))
        row = res["rows"]["all"]
        self.assertEqual(row["completed"], 3)
        self.assertEqual(row["started"], 4)
        total = row["variable"]
        self.assertAlmostEqual(row["per_completed"], total / 3)
        self.assertAlmostEqual(row["per_attempted"], total / 4)
        self.assertGreater(row["per_completed"], row["per_attempted"])

    def test_interview_and_its_session_counted_once(self):
        res = self.run_all()
        self.assertEqual(res["rows"]["all"]["started"], len(SESS))
        self.assertEqual(res["rows"]["interview"]["started"], 1)
        self.assertEqual(res["rows"]["upload"]["started"], 3)
        iv = res["per_session"]["iv1"]
        self.assertGreater(iv["voice"], 0)
        self.assertGreater(iv["llm"], 0)  # its pipeline runs share the session
        self.assertEqual(
            cents(res["rows"]["interview"]["variable"]), cents(iv["total"])
        )

    def test_interview_own_count_minutes_dollars(self):
        res = self.run_all()
        iv = res["interviews"]
        self.assertEqual((iv["count"], iv["linked"], iv["orphan"]), (2, 1, 1))
        self.assertAlmostEqual(iv["minutes"], 3.0)
        self.assertEqual(cents(iv["usd"]), cents(BILLED["voice"]))
        self.assertEqual(cents(iv["orphan_usd"]), 18)  # 1/3 of 0.55 -> 0.18 (remainder to larger)
        self.assertAlmostEqual(res["scale"]["voice"], 0.55 / 3.0)

    def test_orphan_interview_loaded_on_total_not_on_session_rows(self):
        res = self.run_all()
        self.assertEqual(cents(res["orphan"]["voice"]), cents(res["interviews"]["orphan_usd"]))
        rows = res["rows"]
        self.assertEqual(
            cents(rows["all"]["variable"]),
            cents(rows["upload"]["variable"]) + cents(rows["interview"]["variable"]) + cents(res["orphan"]["total"]),
        )

    def test_interview_pointing_at_unknown_session_is_orphan(self):
        res = self.run_all(interviews=[{"session_id": "gone", "duration_s": 30}])
        self.assertEqual(res["interviews"]["orphan"], 1)
        self.assertEqual(cents(res["orphan"]["voice"]), cents(BILLED["voice"]))
        self.assert_conserved(res)

    def test_stt_with_no_recordings(self):
        res = self.run_all(recordings=[])
        self.assertEqual(cents(res["orphan"]["stt"]), cents(BILLED["stt"]))
        self.assertIsNone(res["scale"]["stt"])
        self.assert_conserved(res)

    def test_stt_out_of_window_recordings_get_nothing(self):
        res = self.run_all()
        self.assertEqual(res["per_session"]["c"]["stt"], 0)
        self.assertEqual(cents(res["per_session"]["a"]["stt"]), 24)
        self.assertEqual(cents(res["per_session"]["b"]["stt"]), 73)

    def test_retried_runs_stay_on_their_session(self):
        runs = RUNS + [{"session_id": "c", "status": "completed", "cost_usd": 0.20}]
        res = self.run_all(runs=runs)
        self.assert_conserved(res)
        self.assertEqual(res["runs"], 5)
        self.assertEqual(res["failed_runs"]["count"], 1)


if __name__ == "__main__":
    unittest.main()
