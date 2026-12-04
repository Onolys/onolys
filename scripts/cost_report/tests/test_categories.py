import _paths  # noqa: F401
import unittest

import categories

FIXTURE = [
    ("Cloud Run", "CPU Allocation Time in us-central1", 4.0, "compute"),
    ("Cloud Firestore", "Document Reads", 1.5, "database"),
    ("Cloud Storage", "Standard Storage US", 0.5, "storage"),
    ("Cloud Logging", "Log Volume", 0.25, "logging"),
    ("Cloud Speech-to-Text", "Speech-to-Text V2 Standard Recognition", 3.0, "stt"),
    ("Vertex AI", "Gemini Live API audio input", 2.0, "voice"),
    ("Vertex AI", "Gemini 3 Flash text input tokens", 6.0, "llm"),
    ("Gemini API", "Gemini output tokens", 1.0, "llm"),
    ("Compute Engine", "Mystery SKU", 0.75, "other"),
    ("Networking", "Egress", 0.5, "other"),
]
ROWS = [{"service": s, "sku": k, "cost": c} for s, k, c, _ in FIXTURE]


def totals_of(rows, rules):
    totals = dict.fromkeys(categories.CATEGORIES, 0.0)
    for row, cat in categories.categorize_rows(rows, rules):
        totals[cat] += row["cost"]
    return totals


class CategoriesTest(unittest.TestCase):
    def setUp(self):
        self.rules = categories.load_rules()

    def test_every_row_maps_to_expected_single_category(self):
        for service, sku, _, expected in FIXTURE:
            with self.subTest(service=service, sku=sku):
                got = categories.categorize(service, sku, self.rules)
                self.assertEqual(got, expected)
                self.assertIn(got, categories.CATEGORIES)

    def test_totals_conserved(self):
        totals = totals_of(ROWS, self.rules)
        self.assertAlmostEqual(sum(totals.values()), sum(r["cost"] for r in ROWS))
        self.assertEqual(set(totals), set(categories.CATEGORIES))

    def test_unmapped_goes_to_other(self):
        self.assertEqual(categories.categorize("Zzz", "Qqq", self.rules), "other")
        self.assertEqual(categories.categorize(None, None, self.rules), "other")
        totals = totals_of(ROWS, self.rules)
        self.assertAlmostEqual(totals["other"], 1.25)

    def test_variable_fixed_split(self):
        totals = totals_of(ROWS, self.rules)
        variable, fixed = categories.split_variable_fixed(totals)
        self.assertAlmostEqual(variable, 12.0)
        self.assertAlmostEqual(fixed, 7.5)

    def test_non_usage_rows_have_no_category(self):
        rows = [{"service": "Cloud Run", "sku": "x", "cost": 1.0, "cost_type": "tax"},
                {"service": "Cloud Run", "sku": "x", "cost": 2.0}]
        got = [(r["cost"], c) for r, c in categories.categorize_rows(rows, self.rules)]
        self.assertEqual(got, [(1.0, None), (2.0, "compute")])

    def test_first_match_wins(self):
        rules = categories.load_rules()
        # audio SKU on Vertex must hit voice (earlier) not llm
        self.assertEqual(categories.categorize("Vertex AI", "Gemini audio tokens", rules), "voice")

    def test_unknown_category_rejected(self):
        import tempfile, pathlib
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / "c.toml"
            p.write_text('[[rule]]\ncategory = "bogus"\nservice = "x"\n')
            with self.assertRaises(ValueError):
                categories.load_rules(p)


if __name__ == "__main__":
    unittest.main()
