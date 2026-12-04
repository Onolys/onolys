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
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from config import load_config  # noqa: E402
from sources.doctor import run_doctor  # noqa: E402
from windows import Window, WindowError, resolve_window  # noqa: E402

ENVS = ("prod", "staging", "eval", "all")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cost_report.py", description=__doc__.splitlines()[0])
    p.add_argument("--env", choices=ENVS, default="prod")
    win = p.add_mutually_exclusive_group()
    win.add_argument("--since", metavar="24h|7d|30d", help="default 30d")
    win.add_argument("--day", metavar="YYYY-MM-DD")
    win.add_argument("--month", metavar="YYYY-MM")
    p.add_argument("--csv", metavar="PATH")
    p.add_argument("--scenario", action="append", default=[], metavar="K=V,...",
                   help="repeatable; contents parsed later")
    p.add_argument("--net", action="store_true", help="use cost net of credits")
    p.add_argument("--doctor", action="store_true", help="check sources, compute nothing")
    p.add_argument("--billing-dataset", metavar="DATASET")
    return p


def run(args: argparse.Namespace, now: datetime) -> Window:
    """Resolve the window. Later tasks wire layers and sources."""
    return resolve_window(now, args.since, args.day, args.month)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.doctor:
        envs = load_config()
        if args.billing_dataset:
            envs = {e: {**c, "billing_dataset": args.billing_dataset} for e, c in envs.items()}
        selected = [e for e in envs if args.env in ("all", e)]
        print("\n".join(run_doctor(envs, selected)))
        return 0
    try:
        window = run(args, datetime.now(timezone.utc))
    except WindowError as e:
        parser.error(str(e))
    print(f"Requested window (UTC): {window.start} .. {window.end} exclusive [{window.label}]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
