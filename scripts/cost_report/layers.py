"""Build report layers 1-7 and the eval view as plain data.

Pure stdlib: no google or httpx imports. Sources are injected callables, so tests feed fixtures.
`run(sources, cfg, window)`:

    cfg:     {"env": "prod"|"staging"|"eval", "net": bool (headline basis = net of credits),
              "rules": list[categories.Rule] (optional, default categories.toml),
              "scenarios": list of --scenario strings or scenario.parse_scenario dicts (optional)}
    window:  anything with `.days` (windows.EffectiveWindow works)
    sources: mapping of callables, each called as `fn(env, window)`:

      "billing"(env, window) -> list[dict] | None      billing export rows for the env's project
          {"service": str, "sku": str, "quantity": float, "unit": str,
           "cost": usd gross, "credits": usd signed (<= 0 reduces cost; net = cost + credits),
           "day": "YYYY-MM-DD", "cost_type": "usage" (default) | "tax" | "adjustment" | "rounding_error"}
      "providers"(env, window) -> list[dict] | None    Anthropic/OpenAI admin APIs (None = key missing)
          {"provider": str, "model": str, "cost": usd, "input_tokens": int, "output_tokens": int}
      "usage"(env, window) -> dict                     Firestore, prod/staging
          {"users_total": int, "users_active": int} plus attribution.py inputs:
          "sessions", "runs", "recordings", "interviews" (shapes in attribution.py's docstring)
      "eval_usage"(env, window) -> list[dict]          eval Firestore `eval_cells` (eval env only)
          {"eval_run_id": str, "model": str, "cost_usd": float | None (Firestore estimate),
           "input_tokens": int, "output_tokens": int, "transcripts": int (default 1)}

Result keys: env, basis, layers {"1".."6", "7": None}, warnings, notes, billing_empty.
Layer 7 is scenario.build(layers, cfg['scenarios']) (shape in scenario.py; prod/staging only). Nothing returned carries a uid or session id (only counts and $).
"""

from __future__ import annotations

from collections import defaultdict

import attribution
import categories
import scenario

OTHER_WARN_SHARE = 0.02
RATIO_WARN = 10
MIN_USERS = 5
MIN_WINDOW_DAYS = 28
PACIFIC_NOTE = (
    "Day boundaries are UTC; the GCP console and invoices use US Pacific, "
    "so daily figures can differ at the edges."
)


def _div(a: float, b: float) -> float | None:
    return a / b if b else None


def _basis_cost(row: dict, net: bool) -> float:
    """Row cost on the headline basis (gross, or net of credits with --net)."""
    return float(row.get("cost") or 0) + (float(row.get("credits") or 0) if net else 0.0)


def _layer2(rows: list[dict], providers: list[dict] | None, rules, net: bool) -> dict:
    """Raw bill by service with gross, credits, net; tax/adjustments apart; unmapped in `other`."""
    services: dict[tuple[str, str], dict] = {}
    apart: dict[str, float] = defaultdict(float)
    for r, cat in categories.categorize_rows(rows, rules):
        if cat is None:
            apart[r["cost_type"]] += float(r.get("cost") or 0)
            continue
        s = services.setdefault(
            (r.get("service") or "", cat),
            {"service": r.get("service") or "", "category": cat, "quantity": 0.0,
             "unit": r.get("unit"), "gross": 0.0, "credits": 0.0, "net": 0.0},
        )
        s["quantity"] += float(r.get("quantity") or 0)
        s["gross"] += float(r.get("cost") or 0)
        s["credits"] += float(r.get("credits") or 0)
        s["net"] += float(r.get("cost") or 0) + float(r.get("credits") or 0)
    totals = dict.fromkeys(categories.CATEGORIES, 0.0)
    for s in services.values():
        totals[s["category"]] += s["net"] if net else s["gross"]
    prov: dict[str, float] = defaultdict(float)
    for p in providers or []:
        prov[p["provider"]] += float(p.get("cost") or 0)
    totals["llm"] += sum(prov.values())
    gross = sum(s["gross"] for s in services.values()) + sum(prov.values())
    credits = sum(s["credits"] for s in services.values())
    return {
        "services": sorted(services.values(), key=lambda s: (s["category"], s["service"])),
        "providers": [{"provider": k, "cost": v} for k, v in sorted(prov.items())],
        "providers_skipped": providers is None,
        "category_totals": totals,
        "gross": gross,
        "credits": credits,
        "net": gross + credits,
        "headline": gross + (credits if net else 0.0),
        "apart": dict(apart),
        "other": totals["other"],
    }


def _layer1(usage: dict, providers: list[dict] | None) -> dict:
    """Usage counts: users, sessions, runs, interviews, minutes, tokens by provider/model."""
    sessions, runs = usage.get("sessions", []), usage.get("runs", [])
    ivs = usage.get("interviews", [])
    done = {s["id"] for s in sessions if s.get("completed")}
    failed_ids = {r.get("session_id") for r in runs if r.get("status") == attribution.FAILED}
    known = {s["id"] for s in sessions}
    linked = sum(1 for i in ivs if i.get("session_id") in known)
    fs_tokens = sum(int(r.get("input_tokens") or 0) + int(r.get("output_tokens") or 0) for r in runs)
    by_model: dict[tuple[str, str], dict] = {}
    for p in providers or []:
        m = by_model.setdefault((p["provider"], p.get("model", "")), {"provider": p["provider"], "model": p.get("model", ""), "input_tokens": 0, "output_tokens": 0, "cost": 0.0})
        m["input_tokens"] += int(p.get("input_tokens") or 0)
        m["output_tokens"] += int(p.get("output_tokens") or 0)
        m["cost"] += float(p.get("cost") or 0)
    counter_runs, counter_ivs = usage.get("counter_runs"), usage.get("counter_interviews")
    prov_tokens = sum(m["input_tokens"] + m["output_tokens"] for m in by_model.values())
    return {
        "users_total": usage.get("users_total"),
        "users_active": usage.get("users_active"),
        "sessions_started": len(sessions),
        "sessions_completed": len(done),
        "sessions_failed": sum(1 for s in sessions if s["id"] not in done and s["id"] in failed_ids),
        "runs": len(runs),
        "counter_runs": counter_runs,
        "run_units": usage.get("run_units"),
        "runs_missing": None if counter_runs is None else counter_runs - (usage.get("run_units") or 0),
        "counter_interviews": counter_ivs,
        "interview_units": usage.get("interview_units"),
        "interviews_missing": None if counter_ivs is None else counter_ivs - (usage.get("interview_units") or 0),
        "failed_runs": sum(1 for r in runs if r.get("status") == attribution.FAILED),
        "interviews": {"count": len(ivs), "linked": linked, "orphan": len(ivs) - linked},
        "audio_minutes": sum(int(x.get("duration_ms") or 0) for x in usage.get("recordings", []) if x.get("in_window", True)) / 60000,
        "interview_minutes": sum(float(i.get("duration_s") or 0) for i in ivs) / 60,
        "tokens_by_model": sorted(by_model.values(), key=lambda m: (m["provider"], m["model"])),
        "provider_tokens": prov_tokens,
        "firestore_tokens": fs_tokens,
        "token_coverage": _div(fs_tokens, prov_tokens),
    }


def _layer3(attr: dict, l1: dict, billed: dict) -> dict:
    """Unit costs, with the attribution scale factors."""
    tokens = l1["provider_tokens"] or l1["firestore_tokens"]
    iv = attr["interviews"]
    return {
        "usd_per_audio_min": attr["scale"]["stt"],
        "usd_per_interview_min": attr["scale"]["voice"],
        "usd_per_million_tokens": _div(billed["llm"] * 1e6, tokens),
        "usd_per_run": _div(billed["llm"], l1["runs"]),
        "usd_per_interview": _div(billed["voice"], iv["count"]),
        "scale": dict(attr["scale"]),
    }


def _layer4(attr: dict, fixed: float) -> dict:
    """Per-session averages (completed, attempted), variable only then plus fixed."""
    started_all = attr["rows"]["all"]["started"]
    rows = {}
    for name, g in attr["rows"].items():
        share = fixed * g["started"] / started_all if started_all else 0.0
        plus = g["variable"] + share
        rows[name] = {
            **g,
            "fixed_share": share,
            "per_completed_with_fixed": _div(plus, g["completed"]),
            "per_attempted_with_fixed": _div(plus, g["started"]),
        }
    iv = attr["interviews"]
    return {
        "rows": rows,
        "failed_runs": dict(attr["failed_runs"]),
        "interviews": {"count": iv["count"], "minutes": iv["minutes"], "usd": iv["usd"]},
        "orphan_interviews": {"count": iv["orphan"], "usd": iv["orphan_usd"]},
        "orphan_loaded": attr["orphan"]["total"],
    }


def _layer5(attr: dict, fixed: float, users: int | None, days: int) -> dict:
    """Per-active-user averages, window and monthly-normalized."""
    norm = scenario.MONTH_DAYS / days if days else None
    variable = attr["rows"]["all"]["variable"]
    iv = attr["interviews"]

    def per_user(x: float) -> dict:
        w = _div(x, users or 0)
        return {"window": w, "monthly": w * norm if w is not None and norm else None}

    return {
        "active_users": users,
        "variable": per_user(variable),
        "fixed": per_user(fixed),
        "total": per_user(variable + fixed),
        "fixed_usd_per_month": fixed * norm if norm else None,
        "interviews": {
            "count": per_user(iv["count"]),
            "minutes": per_user(iv["minutes"]),
            "usd": per_user(iv["usd"]),
        },
    }


def _layer6(l2: dict, l1: dict, attr: dict, net: bool) -> dict:
    """Fixed infra per service; interview line repeated for reference."""
    svc = [s for s in l2["services"] if s["category"] not in categories.VARIABLE]
    return {
        "services": [{"service": s["service"], "category": s["category"], "usd": s["net"] if net else s["gross"]} for s in svc],
        "interviews": {"count": l1["interviews"]["count"], "minutes": l1["interview_minutes"], "usd": attr["interviews"]["usd"]},
    }


def _warnings(l1, l2, firestore_est, provider_usd, users, days) -> list[str]:
    """Trigger the PRD warnings."""
    out = []
    total = sum(l2["category_totals"].values())
    if total > 0 and l2["other"] / total > OTHER_WARN_SHARE:
        out.append(f"uncategorized `other` is {l2['other'] / total:.1%} of cost (> 2%): refine categories.toml")
    if provider_usd is not None and (provider_usd > 0 or firestore_est > 0):
        lo, hi = sorted((provider_usd, firestore_est))
        if lo <= 0 or hi / lo > RATIO_WARN:
            out.append(f"provider ${provider_usd:.2f} vs Firestore estimate ${firestore_est:.2f} differ by more than {RATIO_WARN}x")
    if users is not None and users < MIN_USERS:
        out.append(f"n={users}: averages are near-individual, do not share")
    if days < MIN_WINDOW_DAYS:
        out.append(f"window is {days} days (< {MIN_WINDOW_DAYS}): monthly figures overstate cost per user")
    out.append(PACIFIC_NOTE)
    return out


def _eval_view(cells: list[dict], billed_llm: float) -> dict:
    """Eval $ per run, per model, per transcript; Firestore estimate beside the bill, no scaling."""
    est = sum(float(c.get("cost_usd") or 0) for c in cells)
    runs = len({c["eval_run_id"] for c in cells})
    transcripts = sum(int(c.get("transcripts", 1)) for c in cells)
    models: dict[str, dict] = {}
    for c in cells:
        m = models.setdefault(c.get("model", ""), {"model": c.get("model", ""), "cells": 0, "estimate_usd": 0.0})
        m["cells"] += 1
        m["estimate_usd"] += float(c.get("cost_usd") or 0)
    return {
        "eval_runs": runs,
        "transcripts": transcripts,
        "billed_usd": billed_llm,
        "estimate_usd": est,
        "ratio": _div(billed_llm, est),
        "usd_per_run": {"billed": _div(billed_llm, runs), "estimate": _div(est, runs)},
        "usd_per_transcript": {"billed": _div(billed_llm, transcripts), "estimate": _div(est, transcripts)},
        "per_model": sorted(models.values(), key=lambda m: m["model"]),
    }


def _run_eval(sources, cfg, window, l2, providers, billing_empty) -> dict:
    """Eval env: layers 1-3 plus the eval view."""
    env = cfg["env"]
    cells = sources["eval_usage"](env, window) or []
    est = sum(float(c.get("cost_usd") or 0) for c in cells)
    tokens = sum(int(c.get("input_tokens") or 0) + int(c.get("output_tokens") or 0) for c in cells)
    billed_llm = l2["category_totals"]["llm"]
    l1 = {
        "eval_runs": len({c["eval_run_id"] for c in cells}),
        "cells": len(cells),
        "transcripts": sum(int(c.get("transcripts", 1)) for c in cells),
        "tokens": tokens,
    }
    view = _eval_view(cells, billed_llm)
    l3 = {
        "usd_per_million_tokens": _div(billed_llm * 1e6, tokens),
        "usd_per_run": view["usd_per_run"]["billed"],
        "usd_per_transcript": view["usd_per_transcript"]["billed"],
    }
    provider_usd = None if providers is None else sum(float(p.get("cost") or 0) for p in providers)
    warnings = _warnings(l1, l2, est, provider_usd, None, window.days)
    result = {"env": env, "basis": "net" if cfg.get("net") else "gross", "layers": {"1": l1, "2": l2, "3": l3, "4": None, "5": None, "6": None, "7": None},
              "eval_view": view, "warnings": warnings, "notes": [], "billing_empty": billing_empty}
    if billing_empty:
        result["layers"].update({"2": None, "3": None})
        del result["eval_view"]
        result["notes"].append("billing export empty: layers 2-7 skipped")
    return result


def run(sources, cfg: dict, window) -> dict:
    """Build layers 1-6 (and the eval view for the eval env) from injected sources."""
    env, net = cfg["env"], bool(cfg.get("net"))
    rules = cfg.get("rules") or categories.load_rules()
    rows = sources["billing"](env, window)
    providers = sources["providers"](env, window)
    notes = []
    billing_empty = not rows
    l2 = _layer2(rows or [], providers, rules, net)
    if env == "eval":
        return _run_eval(sources, cfg, window, l2, providers, billing_empty)

    usage = sources["usage"](env, window)
    l1 = _layer1(usage, providers)
    result = {"env": env, "basis": "net" if net else "gross", "layers": {"1": l1, "2": None, "3": None, "4": None, "5": None, "6": None, "7": None},
              "warnings": [], "notes": notes, "billing_empty": billing_empty}
    if billing_empty:
        notes.append("billing export empty: layers 2-7 skipped")
        return result
    totals = l2["category_totals"]
    billed = {p: totals[p] for p in categories.VARIABLE}
    attr = attribution.attribute(usage.get("sessions", []), usage.get("runs", []), usage.get("recordings", []), usage.get("interviews", []), billed)
    _, fixed = categories.split_variable_fixed(totals)
    users = usage.get("users_active")
    result["layers"].update({
        "2": l2,
        "3": _layer3(attr, l1, billed),
        "4": _layer4(attr, fixed),
        "5": _layer5(attr, fixed, users, window.days),
        "6": _layer6(l2, l1, attr, net),
    })
    est = sum(float(r.get("cost_usd") or 0) for r in usage.get("runs", []))
    provider_usd = None if providers is None else sum(float(p.get("cost") or 0) for p in providers)
    result["layers"]["7"] = scenario.build(result["layers"], cfg.get("scenarios", []))
    result["warnings"] = _warnings(l1, l2, est, provider_usd, users, window.days)
    result["reconciliation"] = {"billed": attr["billed"], "attributed": attr["attributed"]}
    return result
