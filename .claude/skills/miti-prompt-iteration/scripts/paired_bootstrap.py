"""Is version B really better than version A on the same sessions? Paired line-level F1 bootstrap.

Both runs must cover the same sessions (score_lines.py format). Prints the observed micro-F1
difference (B - A), 95% intervals from resampling turns and from resampling whole sessions (the
honest one: sessions are the unit), P(B better), and per-session differences.

usage (repo root): python paired_bootstrap.py DATASET RUN_A RUN_B --sessions a,b,c [--n 2000]
"""
import argparse
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

CACHE = Path.home() / ".cache/onolys-eval"


def instances(run: Path, sid: str) -> list[dict]:
    doc = json.loads((run / f"{sid}.json").read_text(encoding="utf-8"))
    return doc["instances"] if "instances" in doc else doc["results"][0]["instances"]


def turn_rows(dataset: str, runs: dict[str, Path], sessions: list[str]) -> list[tuple[str, dict]]:
    """Per turn: (session, {run: (tp, fp, fn)})."""
    rows = []
    for sid in sessions:
        gold = {u["turn_id"]: Counter(u["codes"]) for u in
                json.loads((CACHE / dataset / sid / "gold.json").read_text(encoding="utf-8"))["utterance_codes"]}
        coded = {}
        for name, run in runs.items():
            by_turn = defaultdict(Counter)
            for i in instances(run, sid):
                if i["counted"] and i["code"]:
                    by_turn[i["turn_id"]][i["code"]] += 1
            coded[name] = by_turn
        for tid in set(gold).union(*[set(c) for c in coded.values()]):
            human, rec = gold.get(tid, Counter()), {}
            for name in runs:
                got = coded[name].get(tid, Counter())
                tp = sum((human & got).values())
                rec[name] = (tp, sum(got.values()) - tp, sum(human.values()) - tp)
            rows.append((sid, rec))
    return rows


def f1(rows, name) -> float:
    tp = sum(r[1][name][0] for r in rows); fp = sum(r[1][name][1] for r in rows)
    fn = sum(r[1][name][2] for r in rows)
    return 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else 0.0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset"); ap.add_argument("run_a", type=Path); ap.add_argument("run_b", type=Path)
    ap.add_argument("--sessions", required=True); ap.add_argument("--n", type=int, default=2000)
    a = ap.parse_args()
    sessions = [s for s in a.sessions.split(",") if s]
    rows = turn_rows(a.dataset, {"A": a.run_a, "B": a.run_b}, sessions)
    rng = random.Random(11)
    diff = lambda rs: f1(rs, "B") - f1(rs, "A")
    by_session = defaultdict(list)
    for r in rows:
        by_session[r[0]].append(r)
    turns = sorted(diff([rng.choice(rows) for _ in rows]) for _ in range(a.n))
    sess = sorted(diff([r for s in (rng.choice(sessions) for _ in sessions) for r in by_session[s]])
                  for _ in range(a.n))
    lo, hi = int(0.025 * a.n), int(0.975 * a.n) - 1
    per = {s: round(diff(by_session[s]), 3) for s in sessions}
    print(f"B - A micro-F1 {diff(rows):+.3f} | turns 95% [{turns[lo]:+.3f}, {turns[hi]:+.3f}] "
          f"P(B better) {sum(x > 0 for x in turns) / a.n:.2f} | sessions 95% [{sess[lo]:+.3f}, {sess[hi]:+.3f}] "
          f"P(B better) {sum(x > 0 for x in sess) / a.n:.2f}")
    print(f"sessions better / worse / equal: {sum(v > 0 for v in per.values())} / "
          f"{sum(v < 0 for v in per.values())} / {sum(v == 0 for v in per.values())}")
    print("per session:", json.dumps(per))


if __name__ == "__main__":
    main()
