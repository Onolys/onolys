#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = [
#   "google-cloud-bigquery",
#   "google-cloud-firestore",
#   "google-cloud-secret-manager>=2.20",
#   "httpx",
# ]
# ///
"""Read-only cost report (layered real $ per session / active user / month).

Usage:
  uv run scripts/cost_report/cost_report.py --env prod --since 30d
  uv run scripts/cost_report/cost_report.py --env all --month 2026-12 --csv out.csv

Standalone: imports nothing from onolys/ or eval/. Pure logic is stdlib-only.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import categories  # noqa: E402
import layers  # noqa: E402
import pipeline  # noqa: E402
import render  # noqa: E402
import scenario  # noqa: E402
from config import load_config  # noqa: E402
from sources import providers  # noqa: E402
from sources.doctor import run_doctor  # noqa: E402
from windows import EffectiveWindow, Window, WindowError, clamp_window, describe, resolve_window  # noqa: E402

ENVS = ("prod", "staging", "eval", "all")
ALL_ENVS = ("prod", "staging", "eval")
EXIT_BILLING_MISSING = 3
PROVIDER_ENV_VARS = (("anthropic", "ANTHROPIC_ADMIN_API_KEY", "anthropic_admin_key_secret"),
                     ("openai", "OPENAI_ADMIN_API_KEY", "openai_admin_key_secret"))


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cost_report.py", description=__doc__.splitlines()[0])
    p.add_argument("--env", choices=ENVS, default="prod")
    win = p.add_mutually_exclusive_group()
    win.add_argument("--since", metavar="24h|7d|30d", help="default 30d")
    win.add_argument("--day", metavar="YYYY-MM-DD")
    win.add_argument("--month", metavar="YYYY-MM")
    p.add_argument("--csv", metavar="PATH")
    p.add_argument("--scenario", action="append", default=[], metavar="K=V,...",
                   help="repeatable, e.g. users=50,sessions=20,interviews=10,margin=70")
    p.add_argument("--net", action="store_true", help="use cost net of credits")
    p.add_argument("--doctor", action="store_true", help="check sources, compute nothing")
    p.add_argument("--billing-dataset", metavar="DATASET")
    return p


def run(args: argparse.Namespace, now: datetime) -> Window:
    """Resolve the requested window."""
    return resolve_window(now, args.since, args.day, args.month)


def default_fetchers() -> dict:
    """Real source adapters (their google/httpx imports happen inside the calls)."""
    from sources import billing, eval_usage, usage

    return {"billing": billing.fetch_billing, "anthropic": providers.fetch_anthropic,
            "openai": providers.fetch_openai, "usage": usage.fetch_usage,
            "eval_usage": eval_usage.fetch_eval_usage, "environ": None,
            "secret_reader": providers._secret_from_manager}


def _dt(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=timezone.utc)


def fetch_provider_data(window: EffectiveWindow, envs: dict, f: dict) -> list[dict]:
    """Both providers' org-wide data for the window; a missing or unreadable key becomes a skipped marker."""
    first = envs[ALL_ENVS[0]]
    out = []
    for name, env_var, secret_key in PROVIDER_ENV_VARS:
        key, reason = providers.lookup_admin_key(env_var, first[secret_key], first["secret_project"],
                                                 f.get("environ"), f["secret_reader"])
        if key:
            out.append(f[name](key, window.start, window.end))
        else:
            out.append(providers.skipped(name, reason or "no key"))
    return out


def run_env(env: str, requested: Window, args: argparse.Namespace, envs: dict, f: dict,
            provider_cache: dict, rules) -> tuple[dict, list[str]]:
    """Fetch, glue and run layers for one env. Returns (result, window lines)."""
    cfg = envs[env]
    notes: list[str] = []
    try:
        fetched = f["billing"](cfg["gcp_project"], cfg["billing_dataset"], requested.start, requested.end)
    except Exception as e:  # noqa: BLE001 - report class only, never the message
        fetched = {"status": "error", "rows": [], "coverage": {}}
        notes.append(f"billing fetch failed: {type(e).__name__}")
    cov = fetched.get("coverage") or {}
    if fetched["status"] == "ok":
        eff = clamp_window(requested, cov.get("first_full_day"), cov.get("last_full_day"))
    else:
        eff = EffectiveWindow(requested, requested.start, requested.end, ())
    rows = None if eff.empty else pipeline.billing_rows(fetched, eff.start, eff.end)
    if fetched["status"] == "no_table":
        notes.append(f"billing export table not found in {cfg['gcp_project']}.{cfg['billing_dataset']} "
                     "(export not enabled yet?)")
    elif fetched["status"] == "empty" or (fetched["status"] == "ok" and rows is None):
        notes.append("billing export table has no rows in the window")
    if rows:
        sku_note = pipeline.unmapped_sku_note(pipeline.unmapped_skus(rows, rules))
        if sku_note:
            notes.append(sku_note)

    key = (eff.start, eff.end)
    if key not in provider_cache:
        provider_cache[key] = pipeline.provider_rows(fetch_provider_data(eff, envs, f), envs)
    prov, prov_notes = provider_cache[key]
    notes += prov_notes

    srcs = {"billing": lambda e, w: rows,
            "providers": lambda e, w: None if prov is None else prov[env],
            "usage": lambda e, w: pipeline.usage_inputs(f["usage"](cfg["gcp_project"], _dt(eff.start), _dt(eff.end)),
                                                       eff.start, eff.end),
            "eval_usage": lambda e, w: pipeline.eval_cells(f["eval_usage"](cfg["gcp_project"], _dt(eff.start), _dt(eff.end)))}
    result = layers.run(srcs, {"env": env, "net": args.net, "scenarios": args.scenario, "rules": rules}, eff)
    result["notes"] += notes
    if env == "eval" and result["billing_empty"]:
        result["layers"].update({"2": None, "3": None})
        result.pop("eval_view", None)
        result["notes"].append("billing export empty: layers 2-7 skipped")
    prefix = f"[{env}] " if len(envs) > 1 else ""
    return result, [prefix + ln for ln in describe(eff)]


def main(argv: list[str] | None = None, now: datetime | None = None, fetchers: dict | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    envs = load_config()
    if args.billing_dataset:
        envs = {e: {**c, "billing_dataset": args.billing_dataset} for e, c in envs.items()}
    selected = [e for e in ALL_ENVS if args.env in ("all", e)]
    if args.doctor:
        print("\n".join(run_doctor(envs, selected)))
        return 0
    try:
        requested = run(args, now or datetime.now(timezone.utc))
        for text in args.scenario:
            scenario.parse_scenario(text)
    except (WindowError, scenario.ScenarioError) as e:
        parser.error(str(e))
    f = {**default_fetchers(), **(fetchers or {})}
    rules = categories.load_rules()
    results, window_lines, cache, code = [], [], {}, 0
    for env in selected:
        try:
            result, lines = run_env(env, requested, args, envs, f, cache, rules)
        except scenario.ScenarioError as e:
            parser.error(str(e))
        except Exception as e:  # noqa: BLE001 - one env failing must not hide the others
            print(f"[{env}] failed: {type(e).__name__}", file=sys.stderr)
            code = code or 1
            continue
        results.append(result)
        window_lines += lines
        if result["billing_empty"]:
            code = EXIT_BILLING_MISSING if code in (0, EXIT_BILLING_MISSING) else code
    if results:
        print(render.render(results, window_lines), end="")
        if args.csv:
            render.write_csv(results, args.csv)
    return code


if __name__ == "__main__":
    sys.exit(main())
