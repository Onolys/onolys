#!/usr/bin/env python3
"""Fail closed on missing selected checks (prod and eval pipelines) and, for prod, on a PR execution path over 300s."""
from __future__ import annotations

import datetime as dt
import json
import os
import urllib.request
from dataclasses import dataclass, field



@dataclass(frozen=True)
class Pipeline:
    """One CI workflow's gate: job -> routing flag, the guard job and area flag, extra flags that also select a job."""

    guard_job: str
    area_flag: str
    job_flags: dict[str, str]
    extra_flags: dict[str, str] = field(default_factory=dict)
    # PR wall-clock budget in seconds (None = not enforced; each job's own timeout-minutes still applies).
    budget: int | None = None


# The area flag decides whether the pipeline runs at all (push to main: every flag equals it; PR: package flags are narrower).
PROD = Pipeline(
    guard_job="prod-guards",
    area_flag="prod",
    job_flags={
        "prod-engine": "engine",
        "prod-api-unit": "api", "prod-api-emulator": "api", "prod-api-coverage": "api",
        "prod-api-rules": "rules", "prod-api-image-build": "api", "prod-api-image": "api",
        "prod-web": "web", "prod-web-e2e": "web", "prod-infra": "infra",
    },
    extra_flags={"prod-web-e2e": "api"},
    budget=300,
)
# eval-backend-emulators is one matrix job: its result is the aggregate of every shard.
EVAL = Pipeline(
    guard_job="eval-guards",
    area_flag="eval",
    job_flags={
        "eval-infra": "eval-infra",
        "eval-core": "eval-core",
        "eval-backend": "eval-backend", "eval-backend-emulators": "eval-backend", "eval-image": "eval-backend",
        "eval-web": "eval-web",
        "eval-api-contract": "eval-web",
    },
    extra_flags={"eval-api-contract": "eval-backend"},
)
PIPELINES = {"prod": PROD, "eval": EVAL}


def validate(needs: dict, event: str, elapsed: float, pipeline: Pipeline) -> list[str]:
    errors = []
    if needs.get("changes", {}).get("result") != "success":
        errors.append("changes must succeed")
    flags = needs.get("changes", {}).get("outputs", {})
    gated = {pipeline.guard_job: pipeline.area_flag, **pipeline.job_flags}
    for flag in dict.fromkeys(gated.values()):
        if flags.get(flag) not in ("true", "false"):
            errors.append(f"missing/invalid routing flag: {flag}")
    if event != "pull_request":
        # Exact-candidate run: the area decision forces every flag alike (all selected, or all skipped).
        for flag in dict.fromkeys(pipeline.job_flags.values()):
            if flags.get(flag) in ("true", "false") and flags.get(flag) != flags.get(pipeline.area_flag):
                errors.append(
                    f"exact-candidate check must route every flag alike; {flag}={flags.get(flag)} "
                    f"but {pipeline.area_flag}={flags.get(pipeline.area_flag)}")
    for name, flag in gated.items():
        selected = flags.get(flag) == "true"
        if name in pipeline.extra_flags:
            selected = selected or flags.get(pipeline.extra_flags[name]) == "true"
        result = needs.get(name, {}).get("result")
        if result != "success" and (selected or result != "skipped"):
            errors.append(f"{name}: {result} (selected={selected})")
    # Reserve ten seconds for validation, log upload and the final runner teardown.
    if event == "pull_request" and pipeline.budget is not None and elapsed + 10 > pipeline.budget:
        errors.append(f"PR execution budget exceeded: {elapsed:.1f}s + 10s reserve > {pipeline.budget}s")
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
    pipeline = PIPELINES[os.environ["GATE_PIPELINE"]]
    needs = json.loads(os.environ["CI_NEEDS"])
    event = os.environ["CI_EVENT"]
    elapsed = 0.0
    if event == "pull_request" and pipeline.budget is not None:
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
              f"(target {pipeline.budget - 30}s, limit {pipeline.budget}s)")
    errors = validate(needs, event, elapsed, pipeline)
    for error in errors:
        print(f"::error::{error}")
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())
