"""Glue between the source adapters (sources/*) and layers.run: reshape plain dicts, nothing else.

Pure stdlib. No uid or session id leaves this module except as the in-memory ids attribution needs;
uids are only counted (`users_active`).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import date, datetime, timezone

import categories
from sources import providers

UNMAPPED_SKU_LISTED = 5


def billing_rows(fetched: Mapping, start: date, end: date) -> list[dict] | None:
    """layers billing rows for days in [start, end), or None when the export is missing or empty."""
    if fetched.get("status") != "ok":
        return None
    rows = []
    for r in fetched.get("rows", []):
        if not start.isoformat() <= r["day"] < end.isoformat():
            continue
        rows.append({
            "day": r["day"], "service": r["service"], "sku": r["sku"], "unit": r["unit"],
            "quantity": float(r.get("quantity") or 0), "cost": float(r.get("cost") or 0),
            "credits": -abs(float(r.get("credits") or 0)),
            "cost_type": r["cost_type"] if r.get("cost_type") in categories.NON_USAGE else "usage",
        })
    return rows or None


def unmapped_skus(rows: Iterable[Mapping], rules) -> list[tuple[str, str, float]]:
    """(service, sku, gross usd) for usage rows that fall in category `other`, largest first."""
    totals: dict[tuple[str, str], float] = defaultdict(float)
    for r, cat in categories.categorize_rows(rows, rules):
        if cat == categories.UNMAPPED:
            totals[(r.get("service") or "", r.get("sku") or "")] += float(r.get("cost") or 0)
    return sorted(((s, k, v) for (s, k), v in totals.items()), key=lambda t: -t[2])


def unmapped_sku_note(skus: list[tuple[str, str, float]]) -> str | None:
    """Explicit note naming the unmapped SKUs (category `other`), or None when all are mapped."""
    if not skus:
        return None
    shown = "; ".join(f"{s} / {k} ${v:.2f}" for s, k, v in skus[:UNMAPPED_SKU_LISTED])
    more = f"; +{len(skus) - UNMAPPED_SKU_LISTED} more" if len(skus) > UNMAPPED_SKU_LISTED else ""
    return (f"unmapped SKUs in category `other`: {len(skus)} SKU(s), ${sum(v for _, _, v in skus):.2f} "
            f"({shown}{more}); add rules to categories.toml")


def provider_rows(fetched: list[Mapping], cfgs: Mapping[str, Mapping]) -> tuple[dict | None, list[str]]:
    """Per-env layers provider rows `{env: [...], "unassigned": [...]}` plus notes.

    Returns (None, notes) when every provider was skipped; the notes then say which provider and why.
    """
    notes: list[str] = []
    live = []
    for f in fetched:
        if f.get("status") == "skipped":
            notes.append(f"provider {f['provider']} skipped ({f.get('reason', 'no key')}): "
                         "its $ is absent from layers 2-7")
        else:
            live.append(f)
    if not live:
        return None, notes
    env_ids = {e: list(c.get("anthropic_workspace_ids", [])) for e, c in cfgs.items()}
    oai_ids = {e: list(c.get("openai_project_ids", [])) for e, c in cfgs.items()}
    out: dict[str, list[dict]] = {e: [] for e in cfgs}
    out[providers.UNASSIGNED] = []
    for f in live:
        if f["provider"] == "anthropic":
            costs = providers.map_to_env(f["costs"], "workspace_id", env_ids)
            toks = providers.map_to_env(f.get("usage", []), "workspace_id", env_ids)
        else:
            costs = providers.map_to_env(f["costs"], "project_id", oai_ids)
            toks = []
        by: dict[tuple[str, str], dict] = {}
        for c in costs:
            model = c.get("model") or c.get("line_item") or ""
            m = by.setdefault((c["env"], model), {"provider": f["provider"], "model": model, "cost": 0.0,
                                                  "input_tokens": 0, "output_tokens": 0})
            m["cost"] += c["cost_usd"]
        for t in toks:
            m = by.setdefault((t["env"], t.get("model") or ""), {"provider": f["provider"], "model": t.get("model") or "",
                                                                "cost": 0.0, "input_tokens": 0, "output_tokens": 0})
            m["input_tokens"] += int(t.get("input_tokens") or 0) + int(t.get("cache_creation_tokens") or 0) \
                + int(t.get("cache_read_tokens") or 0)
            m["output_tokens"] += int(t.get("output_tokens") or 0)
        for (env, _), m in sorted(by.items()):
            out[env].append(m)
    stray = sum(r["cost"] for r in out[providers.UNASSIGNED])
    if stray or any(not (c.get("anthropic_workspace_ids") or c.get("openai_project_ids")) for c in cfgs.values()):
        names = ", ".join(sorted({r["provider"] for r in out[providers.UNASSIGNED]})) or "none"
        notes.append(f"unmapped provider workspaces/projects (`unassigned`): ${stray:.2f} ({names}) not in any env; "
                     "copy ids from --doctor into config.toml")
    return out, notes


def _parse(ts: str | None) -> datetime | None:
    if not ts:
        return None
    d = datetime.fromisoformat(ts)
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _in(ts: str | None, start: date, end: date) -> bool:
    d = _parse(ts)
    return d is not None and start <= d.astimezone(timezone.utc).date() < end


def _whole_months(start: date, end: date) -> frozenset[str] | None:
    """`YYYY-MM` keys of [start, end) when it is whole calendar months, else None."""
    if start.day != 1 or end.day != 1 or end <= start:
        return None
    out, d = [], start
    while d < end:
        out.append(d.strftime("%Y-%m"))
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return frozenset(out)


def _month_sum(counters: Iterable[Mapping], field: str, months: frozenset[str]) -> int:
    return sum(int(c.get(field) or 0) for c in counters if c.get("month") in months)


def usage_inputs(raw: Mapping, start: date, end: date) -> dict:
    """layers usage dict from fetch_usage output.

    Sessions are those created in [start, end); their runs and recordings follow them. Recordings are
    in_window when the transcribe step started in the window (or has no start time). Active users =
    distinct uids with a session or an interview created in the window (counted, never emitted).
    Counter gap inputs (layer 1 compares counter vs units, same months, same unit) exist for whole-month
    windows only (first day of a month to the first day of a later month): the monthly counters cannot be
    split by day, so any other window leaves all four None. `counter_runs` / `counter_interviews` = sum of
    the `usage/{uid}_{YYYY-MM}` `runs` / `interviews` fields of the window months (None when not fetched).
    `run_units` = sum of `charge.units` of sessions whose `charge` is `held` in a window month.
    `interview_units` = interviews with a window `reservation_month` and not refunded. Sessions are read
    from every fetched one (updated in or after the window), not only those created in it, because a
    session charged in the window may be older; this assumes a charge bumps the session's `updated_at`.
    What the counter holds beyond these units is usage whose docs are gone (deleted sessions).
    """
    sessions, runs, recs, uids = [], [], [], set()
    months = _whole_months(start, end)
    run_units = sum(int(c.get("units") or 1) for s in raw.get("sessions", [])
                    if (c := s.get("charge")) and c.get("state") == "held" and c.get("month") in (months or ()))
    for s in raw.get("sessions", []):
        if not _in(s.get("created_at"), start, end):
            continue
        sessions.append({"id": s["id"], "completed": s.get("latest_report_version") is not None})
        if s.get("uid"):
            uids.add(s["uid"])
        for r in s.get("runs", []):
            u = r.get("usage") or {}
            runs.append({"session_id": s["id"], "status": r.get("status"), "cost_usd": u.get("cost_usd"),
                         "input_tokens": int(u.get("input_tokens") or 0),
                         "output_tokens": int(u.get("output_tokens") or 0)})
        started = s.get("transcribe_started")
        for rec in s.get("recordings", []):
            recs.append({"session_id": s["id"], "duration_ms": rec.get("duration_ms") or 0,
                         "in_window": _in(started, start, end) if started else True})
    interviews = []
    for i in raw.get("interviews", []):
        if not _in(i.get("created_at"), start, end):
            continue
        interviews.append({"session_id": i.get("session_id"), "duration_s": i.get("duration_s") or 0})
        if i.get("uid"):
            uids.add(i["uid"])
    counters = raw.get("usage_counters")
    if months is None:
        counter_runs = counter_ivs = interview_units = run_units = None
    else:
        counter_runs = None if counters is None else _month_sum(counters, "runs", months)
        counter_ivs = None if counters is None else _month_sum(counters, "interviews", months)
        interview_units = sum(1 for i in raw.get("interviews", [])
                              if not i.get("refunded") and i.get("reservation_month") in months)
    return {"users_total": raw.get("users_total"), "users_active": len(uids), "sessions": sessions,
            "runs": runs, "recordings": recs, "interviews": interviews,
            "counter_runs": counter_runs, "run_units": run_units,
            "counter_interviews": counter_ivs, "interview_units": interview_units}


def eval_cells(raw: Mapping) -> list[dict]:
    """layers eval cells from fetch_eval_usage output (one cell = one transcript)."""
    out = []
    for c in raw.get("cells", []):
        u = c.get("usage") or {}
        out.append({"eval_run_id": c.get("eval_run_id"), "model": c.get("model") or "",
                    "cost_usd": c.get("usage_cost_usd"), "input_tokens": int(u.get("input_tokens") or 0),
                    "output_tokens": int(u.get("output_tokens") or 0), "transcripts": 1})
    return out
