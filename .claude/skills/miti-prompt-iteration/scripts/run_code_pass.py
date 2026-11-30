"""Budget-guarded eval run: the MITI code pass (+ reflection split and counting rules) on cached
dataset sessions, using the engine's own `miti` pipeline steps.

Hard limits live in a ledger outside git (~/.cache/onolys-eval/hillclimb/ledger.json):
  - a run is recorded the moment it starts; --max-runs more runs are refused;
  - before each session the projected cost is checked; the run stops before --budget is crossed.
Every run needs explicit user approval first. Pass the approved caps explicitly; the ledger is
cumulative, so --max-runs counts all runs ever recorded in it (use --ledger for a new budget).

usage (repo root, keys loaded; DEFAULT_PRESET=claude for Claude Sonnet 5.5):
  python run_code_pass.py DATASET OUT_DIR --sessions a,b,c --label "<sha>: ..." \
      --budget 3 --max-runs 3 [--ledger PATH]
Only the code pass runs (no globals, no tips): use it for changes that touch the code prompt,
protocol coding text or volley logic. Transcripts and gold come from ~/.cache/onolys-eval.
"""
import argparse
import asyncio
import json
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

import yaml
from onolys_engine import (
    Engine,
    FixtureClient,
    LLMConfig,
    MetricsCollector,
    RunOptions,
    RunRequest,
    Transcript,
    make_client,
)
from onolys_engine.runner import Parallel, Repeat, StepCall, run_entries

CACHE = Path.home() / ".cache/onolys-eval"
DEFAULT_LEDGER = CACHE / "hillclimb/ledger.json"
DEFAULT_USD_PER_WORD = 0.00008  # conservative prior until this run measures its own rate
CODE_STEPS = {"prepare.mark_roles", "prepare.select_span", "segment.volleys", "llm.code_batches",
              "segment.split_on_reflection", "rules.apply", "score.count"}


def code_only(entries: list) -> list:
    """The miti pipeline's code-pass steps, flattened for one run (no globals, tips or report)."""
    out = []
    for e in entries:
        if isinstance(e, Repeat):
            out += code_only(e.body)
        elif isinstance(e, Parallel):
            out += [b for b in e.branches if b.step.name in CODE_STEPS]
        elif isinstance(e, StepCall) and e.step.name in CODE_STEPS:
            out.append(e)
    return out


def _dry_reply(req):
    """Dry run: code each clinician turn's first words as SR (exercises split and counting)."""
    body = json.loads(req.messages[-1].content)
    volleys = {}
    for t in body.get("turns", []):
        if "volley_id" in t:
            volleys.setdefault(t["volley_id"], []).append(
                {"quote": " ".join(t["text"].split()[:4]), "code": "sr", "rationale": "dry run"})
    return {"volleys": [{"volley_id": v, "utterances": u} for v, u in volleys.items()]}


def record_cost(rec: dict) -> float | None:
    from litellm import cost_per_token
    try:
        i, o = cost_per_token(model=rec["model"], prompt_tokens=rec.get("input_tokens", 0),
                              completion_tokens=rec.get("output_tokens", 0),
                              cache_read_input_tokens=rec.get("cache_read_tokens", 0),
                              cache_creation_input_tokens=rec.get("cache_write_tokens", 0))
        return i + o
    except Exception:  # noqa: BLE001 - an unknown price must not lose the run
        return None


async def code_one(dataset: str, session: dict, metrics: MetricsCollector, mode: str = "live") -> dict:
    root = CACHE / dataset / session["session_id"]
    tr = Transcript.model_validate_json((root / "transcript.json").read_text(encoding="utf-8"))
    clin = session["clinician_labels"][0]
    others = {t.speaker for t in tr.turns if t.speaker != clin}
    speaker_map = {"subject": clin, **({"other": next(iter(others))} if len(others) == 1 else {})}
    request = RunRequest(transcript=tr, speaker_map=speaker_map,
                         change_goal=session.get("change_goal") or "Not stated",
                         coded_span=session.get("coded_span"))
    engine = Engine.load("miti")
    llm = make_client(LLMConfig(llm_mode="live")) if mode == "live" else FixtureClient(None, replies=_dry_reply)
    options = RunOptions(llm=llm, metrics=metrics,
                         request_id=f"hc-{uuid.uuid4().hex[:8]}")
    state = engine._state(request, options, metrics)
    state = await run_entries(code_only(engine.pipeline.entries), state, None)
    instances = state.instances
    return {"instances": [i.model_dump(mode="json") for i in instances],
            "warnings": [w.model_dump(mode="json") for w in state.warnings]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset"); ap.add_argument("out_dir")
    ap.add_argument("--sessions", required=True); ap.add_argument("--label", required=True)
    ap.add_argument("--budget", type=float, required=True)
    ap.add_argument("--max-runs", type=int, required=True)
    ap.add_argument("--ledger", type=Path, default=DEFAULT_LEDGER)
    ap.add_argument("--dry-run", action="store_true", help="stub model, no ledger, no cost")
    a = ap.parse_args()
    if a.dry_run:
        manifest = Path(__file__).resolve().parents[1] / "datasets" / f"{a.dataset}.yaml"
        by_id = {s["session_id"]: s for s in yaml.safe_load(manifest.read_text(encoding="utf-8"))["sessions"]}
        for sid in a.sessions.split(","):
            doc = asyncio.run(code_one(a.dataset, by_id[sid], MetricsCollector(), mode="stub"))
            print(f"dry-run {sid}: {len(doc['instances'])} instances, {len(doc['warnings'])} warnings")
        return
    ledger = json.loads(a.ledger.read_text(encoding="utf-8")) if a.ledger.exists() else {"runs": [], "spent_usd": 0.0}
    if len(ledger["runs"]) >= a.max_runs:
        raise SystemExit(f"REFUSED: {len(ledger['runs'])} runs already recorded (max {a.max_runs}).")
    if ledger["spent_usd"] >= a.budget:
        raise SystemExit(f"REFUSED: ${ledger['spent_usd']:.2f} already spent (budget ${a.budget:.2f}).")
    manifest = Path(__file__).resolve().parents[1] / "datasets" / f"{a.dataset}.yaml"
    man = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    by_id = {s["session_id"]: s for s in man["sessions"]}
    run = {"label": a.label, "dataset": a.dataset, "started": datetime.now(UTC).isoformat(),
           "sessions": {}, "spent_usd": 0.0, "status": "running"}
    ledger["runs"].append(run)

    def save() -> None:
        a.ledger.parent.mkdir(parents=True, exist_ok=True)
        a.ledger.write_text(json.dumps(ledger, indent=1), encoding="utf-8")

    save()  # the run counts from here, even if it crashes
    out = Path(a.out_dir); out.mkdir(parents=True, exist_ok=True)
    words_done = 0
    for sid in [s.strip() for s in a.sessions.split(",") if s.strip()]:
        tr = json.loads((CACHE / a.dataset / sid / "transcript.json").read_text(encoding="utf-8"))
        words = sum(len(t["text"].split()) for t in tr["turns"])
        rate = run["spent_usd"] / words_done if words_done else DEFAULT_USD_PER_WORD
        projected = ledger["spent_usd"] + rate * words * 1.25
        if projected > a.budget:
            run["status"] = f"stopped before {sid}: projected ${projected:.2f} > budget ${a.budget:.2f}"
            save(); print(run["status"]); break
        metrics = MetricsCollector(); t0 = time.time()
        doc, error = None, None
        try:
            doc = asyncio.run(code_one(a.dataset, by_id[sid], metrics))
        except Exception as exc:  # noqa: BLE001 - one failed session must not end the run
            error = f"{type(exc).__name__}: {exc}"[:300]
        finally:
            costs = [record_cost(r) for r in metrics.records]
            cost = sum(c for c in costs if c is not None)
            run["spent_usd"] += cost; ledger["spent_usd"] += cost; words_done += words
            run["sessions"][sid] = {"cost_usd": cost, "calls": len(metrics.records),
                                    "unpriced_calls": sum(c is None for c in costs),
                                    "seconds": round(time.time() - t0), "error": error}
            save()
        if doc is None:
            print(f"{sid}: FAILED ({error}), ${cost:.3f}; continuing", flush=True)
            continue
        doc["cost_usd"] = cost
        (out / f"{sid}.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"{sid}: ${cost:.3f}  run ${run['spent_usd']:.2f}  ledger ${ledger['spent_usd']:.2f}", flush=True)
    else:
        run["status"] = "done"
    run["finished"] = datetime.now(UTC).isoformat(); save()
    print(f"run '{a.label}': {run['status']}, ${run['spent_usd']:.2f}; "
          f"ledger: {len(ledger['runs'])} runs, ${ledger['spent_usd']:.2f}")


if __name__ == "__main__":
    main()
