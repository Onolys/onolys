"""Run the engine's own `llm.judge_reflections` step on a saved code-pass run (no new coding).

For each session: rebuild the turns with the engine's prepare steps, load the saved instances
as the model proposed them (counting rules undone), run the judge step, re-apply the protocol
counting rules and write `{"instances": [...]}` for score_lines.py. Ledger-guarded like
run_code_pass.py; --dry-run uses a fake judge that confirms every label (no cost).

usage (repo root, keys loaded, DEFAULT_PRESET=claude):
  python judge_step_offline.py DATASET RUN_DIR OUT_DIR --sessions a,b --label "..." \
      --budget 0.5 --max-runs 1 --ledger PATH [--dry-run]
"""
import argparse
import asyncio
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path

import run_code_pass as rc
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
from onolys_engine.runner import StepCall, run_entries
from onolys_engine.scoring.counts import apply_rules
from onolys_engine.scoring.result import Instance
from onolys_engine.steps.llm_reflections import judge_reflections

CACHE = Path.home() / ".cache/onolys-eval"
PREPARE = {"prepare.mark_roles", "prepare.select_span"}


def _confirm(labels):
    def reply(req):
        items = json.loads(req.messages[-1].content)["items"]
        return {"items": [{"item": i["item"], "markers": [], "label": labels[i["item"]]} for i in items]}
    return reply


async def judge_one(dataset, session, doc, metrics, dry):
    tr = Transcript.model_validate_json((CACHE / dataset / session["session_id"] / "transcript.json").read_text(encoding="utf-8"))
    clin = session["clinician_labels"][0]
    others = {t.speaker for t in tr.turns if t.speaker != clin}
    request = RunRequest(transcript=tr, speaker_map={"subject": clin, **({"other": next(iter(others))} if len(others) == 1 else {})},
                         change_goal=session.get("change_goal") or "Not stated", coded_span=session.get("coded_span"))
    raw = [Instance(**{**i, "counted": i["code"] is not None,
                       "uncounted_reason": None if i["code"] is not None else "uncoded"}) for i in doc["instances"]]
    labels = [i.code for i in raw if i.code in ("sr", "cr")]
    llm = FixtureClient(None, replies=_confirm(labels)) if dry else make_client(LLMConfig(llm_mode="live"))
    engine = Engine.load("miti")
    state = engine._state(request, RunOptions(llm=llm, metrics=metrics, request_id=f"js-{uuid.uuid4().hex[:8]}"), metrics)
    prep = [e for e in engine.pipeline.entries if isinstance(e, StepCall) and e.step.name in PREPARE]
    state = await run_entries(prep, state, None)
    state.instances = raw
    state = await judge_reflections(state, prompt="prompts/reflections.md", group="reflection")
    final = apply_rules(state.instances, engine._protocol.data.get("rules", []))
    flips = sum(a.code != b.code for a, b in zip(raw, state.instances))
    return [i.model_dump(mode="json") for i in final], len(labels), flips


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset"); ap.add_argument("run_dir"); ap.add_argument("out_dir")
    ap.add_argument("--sessions", required=True); ap.add_argument("--label", required=True)
    ap.add_argument("--budget", type=float, required=True); ap.add_argument("--max-runs", type=int, required=True)
    ap.add_argument("--ledger", type=Path, required=True); ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    man = yaml.safe_load((Path(__file__).resolve().parents[1] / "datasets" / f"{a.dataset}.yaml").read_text(encoding="utf-8"))
    by_id = {s["session_id"]: s for s in man["sessions"]}
    ledger = {"runs": [], "spent_usd": 0.0}
    if not a.dry_run:
        ledger = json.loads(a.ledger.read_text(encoding="utf-8")) if a.ledger.exists() else ledger
        if len(ledger["runs"]) >= a.max_runs or ledger["spent_usd"] >= a.budget:
            raise SystemExit(f"REFUSED: ledger has {len(ledger['runs'])} runs, ${ledger['spent_usd']:.2f}")
        run = {"label": a.label, "started": datetime.now(UTC).isoformat(), "spent_usd": 0.0, "sessions": {}}
        ledger["runs"].append(run); a.ledger.parent.mkdir(parents=True, exist_ok=True)
        a.ledger.write_text(json.dumps(ledger, indent=1), encoding="utf-8")
    out = Path(a.out_dir); out.mkdir(parents=True, exist_ok=True)
    for sid in [s for s in a.sessions.split(",") if s]:
        doc = json.loads((Path(a.run_dir) / f"{sid}.json").read_text(encoding="utf-8"))
        if not a.dry_run and ledger["spent_usd"] + 0.06 > a.budget:
            print(f"stopped before {sid}: budget"); break
        metrics = MetricsCollector()
        try:
            inst, n, flips = asyncio.run(judge_one(a.dataset, by_id[sid], doc, metrics, a.dry_run))
            err = None
        except Exception as exc:  # noqa: BLE001 - record and continue
            inst, n, flips, err = doc["instances"], 0, 0, f"{type(exc).__name__}: {exc}"[:200]
        cost = sum(c for c in (rc.record_cost(r) for r in metrics.records) if c is not None) if not a.dry_run else 0.0
        if not a.dry_run:
            run["spent_usd"] += cost; ledger["spent_usd"] += cost
            run["sessions"][sid] = {"reflections": n, "flips": flips, "cost_usd": cost, "error": err}
            a.ledger.write_text(json.dumps(ledger, indent=1), encoding="utf-8")
        (out / f"{sid}.json").write_text(json.dumps({"instances": inst}, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"{sid}: {n} reflections, {flips} switched, ${cost:.3f}" + (f"  ERROR {err}" if err else ""), flush=True)
    if not a.dry_run:
        run["finished"] = datetime.now(UTC).isoformat(); a.ledger.write_text(json.dumps(ledger, indent=1), encoding="utf-8")
        print(f"ledger: {len(ledger['runs'])} runs, ${ledger['spent_usd']:.2f}")


if __name__ == "__main__":
    main()
