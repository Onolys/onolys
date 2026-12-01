#!/usr/bin/env python3
"""Deploy scope gate helper: pick the commit a service runs now as the diff base.

Fails open: any problem returns an empty base, which means "deploy". A non-empty base is the oldest
of the candidate commits (every one must be a full SHA and an ancestor of HEAD).

  deploy_scope.py base --head SHA [--candidates "SHA SHA"] [--override SHA]
prints `base=<sha or empty>` and `reason=<text>` (GITHUB_OUTPUT format) on stdout.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys

SHA = re.compile(r"^[0-9a-f]{40}$")


def _git(repo: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True)


def resolve_base(repo: str, head: str, candidates: list[str], override: str = "", fetch: bool = True) -> tuple[str, str]:
    """Return (base, reason). Empty base = fail open (deploy)."""
    shas = [override] if override else list(dict.fromkeys(candidates))
    if not shas:
        return "", "no running commit to compare with; deploy"
    for sha in shas:
        if not SHA.match(sha):
            return "", f"'{sha}' is not a full commit sha; deploy"
        if _git(repo, "cat-file", "-e", f"{sha}^{{commit}}").returncode != 0 and fetch:
            _git(repo, "fetch", "--no-tags", "origin", sha)
        if _git(repo, "cat-file", "-e", f"{sha}^{{commit}}").returncode != 0:
            return "", f"{sha[:7]} is not readable in this clone; deploy"
        if _git(repo, "merge-base", "--is-ancestor", sha, head).returncode != 0:
            return "", f"{sha[:7]} is not an ancestor of {head[:7]}; deploy"
    base = shas[0]
    if len(shas) > 1:
        out = _git(repo, "merge-base", "--octopus", *shas)
        if out.returncode != 0 or not SHA.match(out.stdout.strip()):
            return "", "could not find the oldest running commit; deploy"
        base = out.stdout.strip()
    if base == head:
        return "", "running commit equals head; redeploy (idempotent)"
    return base, f"diff against running commit {base[:7]}"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("base")
    b.add_argument("--head", required=True)
    b.add_argument("--candidates", default="")
    b.add_argument("--override", default="")
    b.add_argument("--repo", default=".")
    args = p.parse_args(argv)
    base, reason = resolve_base(args.repo, args.head, args.candidates.split(), args.override)
    print(f"base={base}")
    print(f"reason={reason}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
