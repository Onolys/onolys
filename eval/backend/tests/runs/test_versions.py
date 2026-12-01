import subprocess
from pathlib import Path

import onolys_engine
import pytest

from onolys_eval_backend.runs.versions import engine_identity


def test_engine_identity_uses_git_sha_and_public_version_accessor(monkeypatch):
    monkeypatch.setenv("GIT_SHA", "b" * 40)
    monkeypatch.setattr(onolys_engine, "engine_version", lambda: 7)

    assert engine_identity() == {"engine_version": 7, "engine_git_sha": "b" * 40}


def test_engine_identity_resolves_source_checkout_from_another_directory(monkeypatch, tmp_path):
    sha = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=Path(__file__).resolve().parent, text=True
    ).strip()
    monkeypatch.delenv("GIT_SHA", raising=False)
    monkeypatch.setenv("COMMIT_SHA", "c" * 40)
    monkeypatch.chdir(tmp_path)

    assert engine_identity() == {
        "engine_version": onolys_engine.engine_version(),
        "engine_git_sha": sha,
    }


@pytest.mark.parametrize("sha", ["", "dev", "a" * 39, "z" * 40])
def test_engine_identity_rejects_invalid_git_sha(monkeypatch, sha):
    monkeypatch.setenv("GIT_SHA", sha)

    with pytest.raises(RuntimeError, match="GIT_SHA"):
        engine_identity()


def test_engine_identity_reports_unavailable_git_fallback(monkeypatch):
    monkeypatch.delenv("GIT_SHA", raising=False)
    monkeypatch.setenv("PATH", "")

    with pytest.raises(RuntimeError, match="Cannot resolve engine commit"):
        engine_identity()
