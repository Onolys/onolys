"""Engine identity stored on every run at creation."""

import os
import re
import subprocess
from pathlib import Path

import onolys_engine

_SHA = re.compile(r"[0-9a-f]{40}")


def checkout_sha(*, cwd: Path | None = None) -> str | None:
    """Return the checkout's HEAD when Git can resolve it."""
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=cwd, text=True, stderr=subprocess.DEVNULL, timeout=2
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return None


def engine_identity() -> dict:
    """Return the public engine version and the monorepo commit recorded on runs."""
    sha = os.environ.get("GIT_SHA")
    if sha is None:
        sha = checkout_sha(cwd=Path(__file__).resolve().parent)
        if sha is None:
            raise RuntimeError("Cannot resolve engine commit from the local checkout. Set GIT_SHA.")
    if not _SHA.fullmatch(sha):
        raise RuntimeError("Engine commit from GIT_SHA or Git HEAD must be 40 lowercase hex digits")
    return {"engine_version": onolys_engine.engine_version(), "engine_git_sha": sha}
