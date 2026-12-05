import _paths  # noqa: F401
import csv
import io
import unittest
from types import SimpleNamespace

import layers
import render
from test_layers import BILL, WIN, srcs, usage

LINES = ["Window (UTC, whole days): 2026-11-01 .. 2026-11-30 inclusive (30 days) [since 30d]", "  note: start clamped"]
PROV = [{"provider": "anthropic", "model": "m", "cost": 1.0, "input_tokens": 5, "output_tokens": 2}]
SCEN = ["users=50,sessions=20,interviews=10,margin=70"]
CELLS = [{"eval_run_id": "run-1", "model": "m", "cost_usd": 0.5, "input_tokens": 10, "output_tokens": 1}]


def prod(active=10):
    return layers.run(srcs(prov=PROV, use=usage(active)), {"env": "prod", "scenarios": SCEN}, WIN)


def evalr():
    return layers.run(srcs(cells=CELLS), {"env": "eval"}, WIN)


def csv_rows(results):
    buf = io.StringIO()
    render.write_csv(results, buf)
    return list(csv.DictReader(io.StringIO(buf.getvalue()))), buf.getvalue()


class RenderTests(unittest.TestCase):
    def test_window_lines_first(self):
        text = render.render([prod()], LINES)
        self.assertTrue(text.startswith(LINES[0] + "\n" + LINES[1]))

    def test_layers_in_fixed_order(self):
        text = render.render([prod()], LINES)
        pos = [text.index(f"Layer {n}:") for n in range(1, 8)]
        self.assertEqual(pos, sorted(pos))
        self.assertLess(text.index("Env: prod"), pos[0])

    def test_eval_shows_layers_1_to_3_and_view(self):
        text = render.render([evalr()], LINES)
        for n in (1, 2, 3):
            self.assertIn(f"Layer {n}:", text)
        for n in (4, 5, 6, 7):
            self.assertNotIn(f"Layer {n}:", text)
        self.assertIn("Eval view", text)
        self.assertLess(text.index("Layer 3:"), text.index("Eval view"))

    def test_reconciliation_line_per_pool(self):
        text = render.render([prod()], LINES)
        for pool in ("llm", "stt", "voice"):
            line = next(ln for ln in text.splitlines() if ln.startswith(f"Reconciliation {pool}:"))
            self.assertIn("attributed equals billed", line)

    def test_reconciliation_mismatch_flagged(self):
        r = prod()
        r["reconciliation"]["attributed"]["llm"] += 1
        text = render.render([r], LINES)
        self.assertIn("MISMATCH", next(ln for ln in text.splitlines() if ln.startswith("Reconciliation llm:")))

    def test_warnings_and_notes_printed(self):
        r = prod()
        r["notes"].append("provider admin key missing")
        text = render.render([r], LINES)
        self.assertIn("Day boundaries are UTC", text)
        self.assertIn("provider admin key missing", text)

    def test_small_n_line_once(self):
        r = layers.run(srcs(use=usage(3)), {"env": "prod"}, WIN)
        text = render.render([r], LINES)
        self.assertEqual(text.count("n=3: averages are near-individual, do not share"), 1)
        self.assertNotIn("near-individual", render.render([prod()], LINES))

    def test_counter_gap_rendered(self):
        r = prod()
        r["layers"]["1"].update({"counter_runs": 9, "runs_missing": 4})
        text = render.render([r], LINES)
        self.assertIn("runs_missing", text)

    def test_billing_empty(self):
        r = layers.run({**srcs(), "billing": lambda e, w: []}, {"env": "prod"}, WIN)
        text = render.render([r], LINES)
        self.assertIn("Layer 1:", text)
        self.assertNotIn("Layer 2:", text)
        self.assertIn("billing export empty", text)

    def test_csv_unique_per_label(self):
        rows, _ = csv_rows([prod(), evalr()])
        keys = [(r["env"], r["layer"], r["label"], r["metric"]) for r in rows]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(list(rows[0]), ["env", "layer", "label", "metric", "value", "unit"])
        self.assertIn(("prod", "7"), {(r["env"], r["layer"]) for r in rows})
        self.assertIn("eval", {r["layer"] for r in rows})

    def test_csv_to_path(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "out.csv"
            render.write_csv([prod()], p)
            self.assertTrue(p.read_text().startswith("env,layer,label,metric,value,unit"))

    def test_no_ids_in_output(self):
        text = render.render([prod(), evalr()], LINES)
        _, csv_text = csv_rows([prod(), evalr()])
        for bad in ("sid-a", "sid-b", "sid-c", "sid-iv", "run-1", "@", "uid"):
            self.assertNotIn(bad, text)
            self.assertNotIn(bad, csv_text)


if __name__ == "__main__":
    unittest.main()
