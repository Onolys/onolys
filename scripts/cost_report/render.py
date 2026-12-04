"""Render layers.run results as terminal text and long-format CSV.

Pure stdlib. `render(results, window_lines)` returns text; `write_csv(results, dest)` writes
`env,layer,label,metric,value,unit` (one row per unique env/layer/label/metric) to a path or
an open text file. Only counts, $ and fixed labels (service, model, category) are emitted:
no uid, email, session id or free text. Not wired into cost_report.py's run path (Task 9).
"""

from __future__ import annotations

import csv
from pathlib import Path

import categories

TITLES = {
    "1": "Usage",
    "2": "Raw bill",
    "3": "Unit costs",
    "4": "Per session",
    "5": "Per active user",
    "6": "Fixed infrastructure",
    "7": "Design estimate and scenarios",
}
EVAL_LAYERS = ("1", "2", "3")
CSV_COLUMNS = ["env", "layer", "label", "metric", "value", "unit"]
USD_NAMES = {
    "gross", "credits", "net", "headline", "other", "usd", "cost", "variable", "fixed",
    "total", "per_completed", "per_attempted", "fixed_share", "per_completed_with_fixed",
    "per_attempted_with_fixed", "estimate_usd", "billed_usd", "estimate", "billed",
}
MIN_NAMES = {"minutes", "audio_minutes", "interview_minutes", "audio_min", "interview_min"}


def _unit(metric: str) -> str:
    if metric in MIN_NAMES:
        return "min"
    if metric in USD_NAMES or metric.startswith(("usd_", "llm_usd")) or metric.endswith("_usd") or "_usd_" in metric:
        return "usd"
    if metric.startswith(("coverage", "token_coverage", "ratio")) or metric.endswith("_ratio"):
        return "ratio"
    return "count"


def _put(out: list, layer: str, label: str, metrics: dict, units: dict | None = None) -> None:
    for m, v in metrics.items():
        if isinstance(v, (dict, list)):
            continue
        out.append((layer, label, m, v, (units or {}).get(m) or ("text" if isinstance(v, str) else _unit(m))))


def _flat(out, layer, label, d, skip=()):
    _put(out, layer, label, {k: v for k, v in d.items() if k not in skip})


def _l1(l1):
    out = []
    if "eval_runs" in l1:
        _flat(out, "1", "usage", l1)
        return out
    _flat(out, "1", "usage", l1)
    _put(out, "1", "interviews", l1["interviews"])
    for m in l1["tokens_by_model"]:
        _put(out, "1", f"{m['provider']} {m['model']}".strip(), {k: m[k] for k in ("input_tokens", "output_tokens", "cost")})
    return out


def _l2(l2):
    out = []
    for s in l2["services"]:
        _put(out, "2", f"{s['service']} [{s['category']}]", {k: s[k] for k in ("quantity", "gross", "credits", "net")}, {"quantity": "qty"})
    for p in l2["providers"]:
        _put(out, "2", f"provider {p['provider']}", {"cost": p["cost"]})
    _put(out, "2", "category totals", l2["category_totals"], dict.fromkeys(l2["category_totals"], "usd"))
    _put(out, "2", "total", {k: l2[k] for k in ("gross", "credits", "net", "headline")})
    _put(out, "2", "apart", l2["apart"], dict.fromkeys(l2["apart"], "usd"))
    return out


def _l3(l3):
    out = []
    _put(out, "3", "unit costs", l3)
    if "scale" in l3:
        _put(out, "3", "scale", l3["scale"], dict.fromkeys(l3["scale"], "ratio"))
    return out


def _l4(l4):
    out = []
    for name, g in l4["rows"].items():
        _put(out, "4", name, g)
    _put(out, "4", "failed runs", l4["failed_runs"])
    _put(out, "4", "interviews", l4["interviews"])
    _put(out, "4", "orphan interviews", l4["orphan_interviews"])
    _put(out, "4", "orphan loaded", {"usd": l4["orphan_loaded"]})
    return out


def _l5(l5):
    out = []
    _put(out, "5", "active users", {"count": l5["active_users"]})
    for name in ("variable", "fixed", "total"):
        _put(out, "5", name, l5[name], dict.fromkeys(l5[name], "usd"))
    _put(out, "5", "fixed per month", {"usd": l5["fixed_usd_per_month"]})
    for name, unit in (("count", "count"), ("minutes", "min"), ("usd", "usd")):
        _put(out, "5", f"interviews {name}", l5["interviews"][name], dict.fromkeys(l5["interviews"][name], unit))
    return out


def _l6(l6):
    out = []
    for s in l6["services"]:
        _put(out, "6", f"{s['service']} [{s['category']}]", {"usd": s["usd"]})
    _put(out, "6", "interviews", l6["interviews"])
    return out


def _l7(l7):
    out = []
    _put(out, "7", "design", l7["design"])
    _put(out, "7", "design caps", l7["design"]["caps"], dict.fromkeys(l7["design"]["caps"], "count"))
    for c in l7["comparison"]:
        _put(out, "7", c["name"], {k: c[k] for k in ("design", "measured", "used")}, {"design": "usd", "measured": "usd", "used": "text"})
    for i, s in enumerate(l7["scenarios"], 1):
        tag = f"scenario {i}"
        _put(out, "7", f"{tag} inputs", s["inputs"])
        for kind, g in s["per_user_month"].items():
            _put(out, "7", f"{tag} {kind} per user month", g)
        _put(out, "7", tag, {k: s[k] for k in ("variable_usd", "fixed_usd", "cost_usd", "price_usd")})
        _put(out, "7", f"{tag} worst case", s["worst_case"])
        _put(out, "7", f"{tag} sources", s["sources"], dict.fromkeys(s["sources"], "text"))
    return out


def _view(v):
    out = []
    _put(out, "eval", "eval view", v)
    for k in ("usd_per_run", "usd_per_transcript"):
        _put(out, "eval", k, v[k], dict.fromkeys(v[k], "usd"))
    for m in v["per_model"]:
        _put(out, "eval", f"model {m['model']}", {"cells": m["cells"], "estimate_usd": m["estimate_usd"]})
    return out


_BUILD = {"1": _l1, "2": _l2, "3": _l3, "4": _l4, "5": _l5, "6": _l6, "7": _l7}


def records(result: dict) -> list[tuple]:
    """(layer, label, metric, value, unit) in fixed layer order, unique per key, no ids."""
    out: list[tuple] = []
    for n in ("1", "2", "3", "4", "5", "6", "7"):
        data = result["layers"].get(n)
        if data is not None:
            out += _BUILD[n](data)
    if result.get("eval_view"):
        out += _view(result["eval_view"])
    for pool, billed in (result.get("reconciliation") or {}).get("billed", {}).items():
        att = result["reconciliation"]["attributed"].get(pool)
        _put(out, "recon", pool, {"billed": billed, "attributed": att}, {"billed": "usd", "attributed": "usd"})
    seen, uniq = set(), []
    for r in out:
        if r[:3] not in seen:
            seen.add(r[:3])
            uniq.append(r)
    return uniq


def write_csv(results: list[dict], dest) -> None:
    """Write long-format CSV to a path or an open text file."""
    if isinstance(dest, (str, Path)):
        with open(dest, "w", newline="", encoding="utf-8") as f:
            return write_csv(results, f)
    w = csv.writer(dest, lineterminator="\n")
    w.writerow(CSV_COLUMNS)
    for res in results:
        for layer, label, metric, value, unit in records(res):
            w.writerow([res["env"], layer, label, metric, "" if value is None else repr(value) if isinstance(value, float) else value, unit])


def _fmt(v, unit: str) -> str:
    if v is None:
        return "n/a"
    if isinstance(v, str):
        return v
    if unit == "usd":
        return f"${v:,.2f}" if abs(v) >= 1 else f"${v:,.4f}"
    if isinstance(v, float):
        return f"{v:,.2f}"
    return f"{v:,}"


def _table(recs: list[tuple]) -> list[str]:
    rows = [(label, metric, _fmt(v, unit), unit) for _, label, metric, v, unit in recs]
    w1 = max(len(r[0]) for r in rows)
    w2 = max(len(r[1]) for r in rows)
    w3 = max(len(r[2]) for r in rows)
    lines, prev = [], None
    for label, metric, val, unit in rows:
        lines.append(f"  {label if label != prev else '':<{w1}}  {metric:<{w2}}  {val:>{w3}}  {unit}".rstrip())
        prev = label
    return lines


def _reconciliation(res: dict) -> list[str]:
    rec = res.get("reconciliation")
    if not rec:
        return []
    lines = []
    for pool, billed in rec["billed"].items():
        att = rec["attributed"].get(pool)
        ok = att is not None and abs(att - billed) <= 1e-6 * max(1.0, abs(billed))
        verdict = "attributed equals billed" if ok else "MISMATCH, attributed differs from billed"
        lines.append(f"Reconciliation {pool}: billed {_fmt(billed, 'usd')}, attributed {_fmt(att, 'usd')}: {verdict}")
    return lines


def _env_text(res: dict) -> list[str]:
    recs = records(res)
    lines = ["", f"Env: {res['env']} (basis: {res['basis']})"]
    for n in ("1", "2", "3", "4", "5", "6", "7"):
        part = [r for r in recs if r[0] == n]
        if res["layers"].get(n) is None or not part:
            continue
        lines += ["", f"Layer {n}: {TITLES[n]}"] + _table(part)
    view = [r for r in recs if r[0] == "eval"]
    if view:
        lines += ["", "Eval view"] + _table(view)
    rec = _reconciliation(res)
    if rec:
        lines += [""] + rec
    users = res["layers"]["1"].get("users_active") if res["layers"].get("1") else None
    warnings = list(res.get("warnings", []))
    if users is not None and users < 5:
        warnings = [w for w in warnings if not w.startswith("n=")]
        warnings.insert(0, f"n={users}: averages are near-individual, do not share")
    items = [f"warning: {w}" for w in warnings] + [f"note: {n}" for n in res.get("notes", [])]
    if items:
        lines += [""] + items
    return lines


def render(results: list[dict], window_lines: list[str]) -> str:
    """Window lines first, then each env's layers 1..7 (eval: 1-3 plus eval view)."""
    lines = list(window_lines)
    for res in results:
        lines += _env_text(res)
    return "\n".join(lines) + "\n"
