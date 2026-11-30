"""Score saved full-engine or code-pass artifacts against human gold, line by line.

Turn-level matching, all codes (multi-code turns included): a human code on a turn is a true
positive when the engine counted the same code on that turn. Reports micro-F1, per-code
P/R/F1, macro-F1 (codes with support >= 5), session count MAE, and error buckets.

usage (repo root):
  python score_lines.py DATASET RUN_DIR [--sessions a,b,c] [--json OUT]
RUN_DIR holds <session>.json files, each a MitiResult-like dict with results[0].instances,
or a {"instances": [...]} dict written by run_code_pass.py.
Reads transcripts and gold from ~/.cache/onolys-eval/<DATASET>/<session>/ (outside git).
"""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

CODES = ["gi", "persuade", "persuade_permission", "question", "sr", "cr", "affirm",
         "seek_collab", "emphasize_autonomy", "confront"]
CACHE = Path.home() / ".cache/onolys-eval"


def instances_of(doc: dict) -> list[dict]:
    if "instances" in doc:
        return doc["instances"]
    return doc["results"][0]["instances"]


def score_session(dataset: str, session: str, doc: dict) -> dict:
    root = CACHE / dataset / session
    gold = json.loads((root / "gold.json").read_text(encoding="utf-8"))
    inst = instances_of(doc)
    by_turn = defaultdict(list)
    for i in inst:
        by_turn[i["turn_id"]].append(i)
    tp, fn, fp = Counter(), Counter(), Counter()
    buckets = Counter()
    examples = defaultdict(list)
    for u in gold["utterance_codes"]:
        tid = u["turn_id"]
        human = Counter(u["codes"])
        counted = Counter(i["code"] for i in by_turn[tid] if i["counted"] and i["code"])
        proposed = {i["code"] for i in by_turn[tid] if i["code"]}
        for code, n in human.items():
            hit = min(n, counted[code])
            tp[code] += hit
            for _ in range(n - hit):
                fn[code] += 1
                others = [c for c in counted if c not in human]
                if others:
                    key = f"{code}->{others[0]}"
                elif code in proposed:
                    key = f"{code}->none(volley rule removed it)"
                elif by_turn[tid]:
                    key = f"{code}->none(engine left uncoded)"
                else:
                    key = f"{code}->none(no utterance located)"
                buckets[key] += 1
                examples[key].append({"session": session, "turn": tid})
        for code, n in counted.items():
            extra = n - min(n, human[code])
            if extra > 0:
                fp[code] += extra
                if not human:
                    buckets[f"none->{code}"] += extra
    counts = Counter(i["code"] for i in inst if i["counted"] and i["code"])
    gold_counts = gold.get("counts") or {}
    diffs = [abs(counts[c] - gold_counts[c]) for c in CODES if gold_counts.get(c) is not None]
    return {"tp": tp, "fn": fn, "fp": fp, "buckets": buckets, "examples": examples,
            "count_mae": sum(diffs) / len(diffs) if diffs else None,
            "counts": dict(counts), "gold_counts": gold_counts}


def prf(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return p, r, (2 * p * r / (p + r) if p + r else 0.0)


def aggregate(results: dict[str, dict]) -> dict:
    tp, fn, fp, buckets = Counter(), Counter(), Counter(), Counter()
    examples = defaultdict(list)
    for r in results.values():
        tp.update(r["tp"]); fn.update(r["fn"]); fp.update(r["fp"]); buckets.update(r["buckets"])
        for k, v in r["examples"].items():
            examples[k].extend(v)
    per_code = {}
    for c in CODES:
        p, rc, f = prf(tp[c], fp[c], fn[c])
        per_code[c] = {"support": tp[c] + fn[c], "tp": tp[c], "fp": fp[c], "fn": fn[c],
                       "precision": p, "recall": rc, "f1": f}
    _, _, micro = prf(sum(tp.values()), sum(fp.values()), sum(fn.values()))
    eligible = [c for c in CODES if per_code[c]["support"] >= 5]
    macro = sum(per_code[c]["f1"] for c in eligible) / len(eligible) if eligible else 0.0
    maes = [r["count_mae"] for r in results.values() if r["count_mae"] is not None]
    return {"sessions": len(results), "micro_f1": micro, "macro_f1": macro,
            "macro_codes": eligible, "count_mae": sum(maes) / len(maes) if maes else None,
            "per_code": per_code, "buckets": dict(buckets.most_common()),
            "examples": {k: v for k, v in examples.items()}}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset"); ap.add_argument("run_dir")
    ap.add_argument("--sessions"); ap.add_argument("--json")
    a = ap.parse_args()
    run = Path(a.run_dir)
    wanted = set(a.sessions.split(",")) if a.sessions else None
    results = {}
    for f in sorted(run.glob("*.json")):
        sid = f.stem.split(".")[0]
        if wanted and sid not in wanted:
            continue
        results[sid] = score_session(a.dataset, sid, json.loads(f.read_text(encoding="utf-8")))
    agg = aggregate(results)
    print(f"{a.dataset} {run.name}: {agg['sessions']} sessions | micro-F1 {agg['micro_f1']:.3f} | "
          f"macro-F1 {agg['macro_f1']:.3f} | count MAE {agg['count_mae']:.2f}")
    for c, v in agg["per_code"].items():
        print(f"  {c:20} n={v['support']:3}  P={v['precision']:.2f} R={v['recall']:.2f} F1={v['f1']:.2f}")
    print("top error buckets:")
    for k, n in list(agg["buckets"].items())[:15]:
        print(f"  {n:3}  {k}")
    if a.json:
        Path(a.json).write_text(json.dumps(agg, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
