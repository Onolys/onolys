#!/usr/bin/env python3
"""Diff base for CI routing and deploy scope: the commit of the last fully green run of a workflow on main.

Fails open: any problem (no green run yet, API error, unreadable commit, not an ancestor of head, base equals head)
returns an empty base, which callers read as "run everything / deploy". A non-empty base is always a full 40-char SHA.
Nothing from the environment or the arguments is echoed unvalidated: reasons are fixed strings plus hex SHAs.

  last_green.py base --head SHA --workflow prod-ci.yml [--event push] [--override SHA]
prints `base=<sha or empty>` and `reason=<text>` (GITHUB_OUTPUT format) on stdout. Needs `gh` with GH_TOKEN
(`actions: read`) and GITHUB_REPOSITORY unless --override is given.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from typing import Callable

FULL = re.compile(r"^[0-9a-f]{40}$")
USER_SHA = re.compile(r"^[0-9a-f]{7,40}$")
WORKFLOW = re.compile(r"^[A-Za-z0-9._-]+\.ya?ml$")
EVENT = re.compile(r"^[a-z_]*$")
REPO = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")


def _git(repo: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True)


def gh_last_green(workflow: str, event: str = "", repo: str | None = None) -> str:
    """head_sha of the newest successful run of `workflow` on main ('' when there is none)."""
    repo = repo or os.environ.get("GITHUB_REPOSITORY", "")
    if not (REPO.match(repo) and WORKFLOW.match(workflow) and EVENT.match(event)):
        raise ValueError("invalid repository, workflow or event")
    query = "branch=main&status=success&per_page=1" + (f"&event={event}" if event else "")
    proc = subprocess.run(["gh", "api", f"repos/{repo}/actions/workflows/{workflow}/runs?{query}"],
                          capture_output=True, text=True, check=True, timeout=60)
    runs = json.loads(proc.stdout).get("workflow_runs", [])
    return runs[0]["head_sha"] if runs else ""


def resolve_base(repo: str, head: str, workflow: str, override: str = "", event: str = "", fetch: bool = True,
                 api: Callable[[str, str], str] = gh_last_green) -> tuple[str, str]:
    """Return (base, reason). Empty base = fail open (full run / deploy)."""
    if not FULL.match(head):
        return "", "head is not a full commit sha; full run"
    if override:
        if not USER_SHA.match(override):
            return "", "base override is not a hex commit sha; full run"
        sha, label = override, "override"
    else:
        try:
            sha = api(workflow, event)
        except Exception:  # fail open on any API, network or parse error
            return "", "could not read the last green run; full run"
        if not sha:
            return "", f"no green run of {workflow} on main yet; full run"
        if not FULL.match(sha):
            return "", "last green run has no valid commit sha; full run"
        label = "last green"
    if _git(repo, "cat-file", "-e", f"{sha}^{{commit}}").returncode != 0 and fetch and FULL.match(sha):
        _git(repo, "fetch", "--no-tags", "origin", sha)
    full = _git(repo, "rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}")
    if full.returncode != 0 or not FULL.match(full.stdout.strip()):
        return "", f"{label} commit is not readable in this clone; full run"
    base = full.stdout.strip()
    if _git(repo, "merge-base", "--is-ancestor", base, head).returncode != 0:
        return "", f"{label} commit {base[:7]} is not an ancestor of {head[:7]}; full run"
    if base == head:
        return "", f"{label} commit equals head; full run"
    return base, f"diff against {label} commit {base[:7]}"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("base")
    b.add_argument("--head", required=True)
    b.add_argument("--workflow", required=True)
    b.add_argument("--event", default="")
    b.add_argument("--override", default="")
    b.add_argument("--repo", default=".")
    args = p.parse_args(argv)
    base, reason = resolve_base(args.repo, args.head, args.workflow, args.override, args.event)
    print(f"base={base}")
    print(f"reason={reason}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
