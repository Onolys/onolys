#!/usr/bin/env python3
"""Fail closed on missing selected checks and on a PR execution path over 300s."""
from __future__ import annotations

import datetime as dt
import json
import os
import urllib.request

# prod-ci jobs gated by `changes` outputs. The area flag decides whether the pipeline runs at all
# (push to main: every flag equals it; PR: package flags are narrower).
JOB_FLAGS = {
    "prod-engine": "engine",
    "prod-api-unit": "api", "prod-api-emulator": "api", "prod-api-coverage": "api",
    "prod-api-rules": "rules", "prod-api-image": "api",
    "prod-web": "web", "prod-web-e2e": "web", "prod-infra": "infra",
}
GUARD_JOB = "prod-guards"
AREA_FLAG = "prod"


def validate(needs: dict, event: str, elapsed: float) -> list[str]:
    errors = []
    if needs.get("changes", {}).get("result") != "success":
        errors.append("changes must succeed")
    flags = needs.get("changes", {}).get("outputs", {})
    gated = {GUARD_JOB: AREA_FLAG, **JOB_FLAGS}
    for flag in dict.fromkeys(gated.values()):
        if flags.get(flag) not in ("true", "false"):
            errors.append(f"missing/invalid routing flag: {flag}")
    if event != "pull_request":
        # Exact-candidate run: the area decision forces every flag alike (all selected, or all skipped).
        for flag in dict.fromkeys(JOB_FLAGS.values()):
            if flags.get(flag) in ("true", "false") and flags.get(flag) != flags.get(AREA_FLAG):
                errors.append(
                    f"exact-candidate check must route every flag alike; {flag}={flags.get(flag)} "
                    f"but {AREA_FLAG}={flags.get(AREA_FLAG)}")
    for name, flag in gated.items():
        selected = flags.get(flag) == "true"
        if name == "prod-web-e2e":
            selected = selected or flags.get("api") == "true"
        result = needs.get(name, {}).get("result")
        if result != "success" and (selected or result != "skipped"):
            errors.append(f"{name}: {result} (selected={selected})")
    # Reserve ten seconds for validation, log upload and the final runner teardown.
    if event == "pull_request" and elapsed + 10 > 300:
        errors.append(f"PR execution budget exceeded: {elapsed:.1f}s + 10s reserve > 300s")
    return errors


def elapsed_from_jobs(data: dict, now: dt.datetime) -> float:
    if data["total_count"] > 100 or data["total_count"] != len(data["jobs"]):
        raise RuntimeError("incomplete job list; cannot verify execution budget")
    starts = []
    for job in data["jobs"]:
        if job["status"] not in ("queued", "waiting", "pending", "in_progress", "completed"):
            raise RuntimeError("unknown job status; cannot verify execution budget")
        if job["status"] not in ("in_progress", "completed") or job["conclusion"] == "skipped":
            continue
        if not job["started_at"]:
            raise RuntimeError("running/completed job lacks start timestamp")
        starts.append(dt.datetime.fromisoformat(job["started_at"]))
    if not starts:
        raise RuntimeError("no started jobs; cannot verify execution budget")
    elapsed = (now - min(starts)).total_seconds()
    if elapsed < 0:
        raise RuntimeError("job start timestamp is in the future")
    return elapsed


def main() -> int:
    needs = json.loads(os.environ["CI_NEEDS"])
    event = os.environ["CI_EVENT"]
    elapsed = 0.0
    if event == "pull_request":
        # Include checkout, setup, all serial tails and runner handoffs. Queue time before
        # the first job starts is excluded. API/auth failures fail this check, never pass it.
        url = (f"https://api.github.com/repos/{os.environ['GH_REPO']}/actions/runs/"
               f"{os.environ['GH_RUN_ID']}/jobs?per_page=100&filter=latest")
        request = urllib.request.Request(url, headers={
            "Authorization": f"Bearer {os.environ['GH_TOKEN']}",
            "Accept": "application/vnd.github+json",
        })
        with urllib.request.urlopen(request, timeout=15) as response:
            data = json.load(response)
        elapsed = elapsed_from_jobs(data, dt.datetime.now(dt.UTC))
        print(f"PR required path so far: {elapsed:.1f}s + 10s completion reserve "
              "(target 270s, limit 300s)")
    errors = validate(needs, event, elapsed)
    for error in errors:
        print(f"::error::{error}")
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())
