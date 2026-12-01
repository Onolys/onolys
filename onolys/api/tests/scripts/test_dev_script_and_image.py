"""The one-command local run (`onolys/api/scripts/dev.sh`) and the single image's contract
(Dockerfile + entrypoint) match what Cloud Run (the Terraform services) provides: PORT and
SERVICE_MODE api|worker|combined, ffmpeg, GIT_SHA build arg, vendored Redoc.
The image build itself is a CI/CD step; here we check the files and run the entrypoint."""

import json
import os
import re
import shutil
import socket
import stat
import subprocess
import tomllib
from pathlib import Path

import pytest

API = Path(__file__).resolve().parents[2]
REPO = API.parent.parent
DEV = API / "scripts/dev.sh"
DOCKERFILE = API / "Dockerfile"
ENTRYPOINT = API / "docker-entrypoint.sh"
SERVICES_TF = REPO / "onolys/infra/modules/environment/services.tf"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


needs_tools = pytest.mark.skipif(
    not all(shutil.which(t) for t in ("uv", "ffmpeg", "curl", "jq", "bash", "java", "firebase")),
    reason="uv/ffmpeg/curl/jq/java/firebase missing",
)


def test_dev_script_preflight_and_flags(tmp_path):
    assert DEV.stat().st_mode & stat.S_IXUSR
    env = {**os.environ, "PORT": str(free_port())}
    ok = subprocess.run([str(DEV), "--check"], env=env, capture_output=True, text=True)
    missing_tools = [tool for tool in ("uv", "curl", "java", "firebase") if not shutil.which(tool)]
    if missing_tools:
        assert ok.returncode == 1
        assert all(f"'{tool}' not found" in ok.stderr for tool in missing_tools)
    else:
        assert ok.returncode == 0 and "preflight ok" in ok.stdout
    missing = subprocess.run(
        [str(DEV), "--check"],
        env={**env, "FIREBASE_CONFIG": str(tmp_path / "missing.json")},
        capture_output=True, text=True,
    )
    assert missing.returncode == 1 and "Firebase config not found" in missing.stderr
    bad = subprocess.run([str(DEV), "--nope"], env=env, capture_output=True, text=True)
    assert bad.returncode == 2
    with socket.socket() as s:  # a busy port is a clear preflight failure, not a hang
        s.bind(("127.0.0.1", 0))
        s.listen()
        busy = subprocess.run(
            [str(DEV), "--check"],
            env={**os.environ, "PORT": str(s.getsockname()[1])},
            capture_output=True,
            text=True,
        )
    assert busy.returncode == 1 and "in use" in busy.stderr


@pytest.mark.integration
@pytest.mark.nightly  # Boots both vendor emulators and runs upload through report_ready.
@needs_tools
def test_dev_script_checks_and_runs_combined_quickstart(tmp_path):
    firestore_port, auth_port = free_port(), free_port()
    config = tmp_path / "firebase.json"
    config.write_text(json.dumps({"emulators": {
        "firestore": {"host": "127.0.0.1", "port": firestore_port},
        "auth": {"host": "127.0.0.1", "port": auth_port},
        "ui": {"enabled": False},
        "singleProjectMode": True,
    }}))
    for _ in range(2):  # free_port() can lose its port to another xdist worker: retry once
        out = subprocess.run(
            [str(DEV), "--quickstart"],
            env={
                **os.environ, "PORT": str(free_port()), "UV_NO_SYNC": "1",
                "FIREBASE_CONFIG": str(config),
                "FIRESTORE_EMULATOR_HOST": f"127.0.0.1:{firestore_port}",
                "FIREBASE_AUTH_EMULATOR_HOST": f"127.0.0.1:{auth_port}",
            },
            capture_output=True,
            text=True,
            timeout=180,
        )
        if not (out.returncode == 1 and "in use" in out.stderr):
            break
    assert out.returncode == 0, out.stderr
    report = json.loads(out.stdout.strip().splitlines()[-1])
    assert report["version"] == 1 and report["report"]["scorecard"]


def test_dockerfile_matches_the_cloud_run_contract():
    df = DOCKERFILE.read_text()
    assert "ffmpeg" in df, "the validate step needs ffmpeg/ffprobe in the image"
    assert re.search(r"^ARG GIT_SHA", df, re.M) and "GIT_SHA=${GIT_SHA}" in df
    assert 'ENTRYPOINT ["docker-entrypoint.sh"]' in df and "USER onolys" in df
    assert "COPY onolys/api/src onolys/api/src" in df
    assert "uv sync --frozen" in df and "--package onolys-api" in df
    ignore = (REPO / ".dockerignore").read_text().split()
    assert {"**/.git", ".worktrees", "**/node_modules", "**/.venv"} <= set(ignore)
    assert ENTRYPOINT.stat().st_mode & stat.S_IXUSR


def test_service_modes_in_terraform_are_accepted_by_the_entrypoint():
    pattern = r'name\s*=\s*"SERVICE_MODE"\s*value\s*=\s*"(\w+)"'
    modes = set(re.findall(pattern, SERVICES_TF.read_text()))
    assert modes == {"api", "worker"}, modes
    script = ENTRYPOINT.read_text()
    assert all(m in script for m in (*modes, "combined"))


def run_entrypoint(tmp_path, **env):
    shim = tmp_path / "bin"
    shim.mkdir(exist_ok=True)
    uvicorn = shim / "uvicorn"
    uvicorn.write_text('#!/bin/sh\necho "mode=$SERVICE_MODE args=$*"\n')
    uvicorn.chmod(0o755)
    base = {k: v for k, v in os.environ.items() if k not in ("SERVICE_MODE", "PORT")}
    return subprocess.run(
        ["sh", str(ENTRYPOINT)],
        env={**base, "PATH": f"{shim}:{os.environ['PATH']}", **env},
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize("mode", ["api", "worker", "combined"])
def test_entrypoint_execs_uvicorn_on_port_with_each_mode(tmp_path, mode):
    r = run_entrypoint(tmp_path, SERVICE_MODE=mode, PORT="9123")
    assert r.returncode == 0, r.stderr
    assert f"mode={mode}" in r.stdout
    assert "--factory onolys_api.app:create_app" in r.stdout
    assert "--host 0.0.0.0 --port 9123" in r.stdout


def test_entrypoint_defaults_and_rejects_unknown_mode(tmp_path):
    r = run_entrypoint(tmp_path)
    assert r.returncode == 0 and "mode=api" in r.stdout and "--port 8080" in r.stdout
    bad = run_entrypoint(tmp_path, SERVICE_MODE="both")
    assert bad.returncode == 2 and "SERVICE_MODE" in bad.stderr


def test_dockerfile_copies_workspace_manifests_and_required_sources():
    code = re.sub(r"^\s*#.*$", "", DOCKERFILE.read_text(), flags=re.M)
    assert not re.search(r"PROTOCOLS_DIR|CONTRACTS_DIR", code)
    assert "COPY pyproject.toml uv.lock ./" in code
    assert "COPY onolys/engine onolys/engine" in code
    assert "COPY onolys/api/src onolys/api/src" in code
    assert "uv sync --frozen --no-dev --no-editable" in code

    ws = tomllib.loads((REPO / "pyproject.toml").read_text())["tool"]["uv"]["workspace"]
    members = {
        manifest.parent.relative_to(REPO).as_posix()
        for pattern in ws["members"]
        for manifest in REPO.glob(f"{pattern}/pyproject.toml")
    } - set(ws.get("exclude", []))
    assert {"onolys/api", "onolys/engine"} <= members
    copied = set(re.findall(r"^COPY\s+(\S+)/pyproject\.toml\s", code, re.M))
    assert copied == members, f"Dockerfile manifests drifted from workspace: {copied ^ members}"
    for member in members:
        assert f"COPY {member}/pyproject.toml {member}/pyproject.toml" in code

    copy_sources = set(re.findall(r"^COPY\s+(?:--\S+\s+)?(\S+)", code, re.M))
    assert "protocols" not in copy_sources
    assert not any(path.startswith("docs/contracts") for path in copy_sources)
    # The product image carries other members' manifests only (uv needs them to resolve the lock), no code.
    foreign = {p for p in copy_sources if any(p == m or p.startswith(f"{m}/") for m in members - {"onolys/api", "onolys/engine"})}
    assert foreign == {f"{m}/pyproject.toml" for m in members - {"onolys/api", "onolys/engine"}}
    assert "COPY onolys/infra/models.yaml /app/config/models.yaml" in code


def test_wheel_omits_the_dev_only_docs(tmp_path):
    """The image installs the wheel: vendored Redoc and the docs router stay out of it."""
    import subprocess
    import zipfile

    subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(tmp_path)],
        cwd=API, check=True, capture_output=True, timeout=300,
    )
    (wheel,) = tmp_path.glob("onolys_api-*.whl")
    names = zipfile.ZipFile(wheel).namelist()
    assert "onolys_api/app.py" in names and "onolys_api/api_docs.py" in names
    assert not [n for n in names if "static/" in n or "redoc" in n or n.endswith("dev_docs.py")]
