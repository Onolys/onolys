"""Eval has no config copies: models, routes, stt providers and prices live once in onolys/infra."""

import re
import tomllib
from pathlib import Path

import yaml
from helpers.paths import INFRA, MODELS_YAML, PRICES_YAML, ROUTES_YAML
from onolys_engine.support import load_registry

REPO = INFRA.parents[1]
DOCKERFILE = REPO / "eval/backend/Dockerfile"
DOCKERIGNORE = REPO / "eval/backend/Dockerfile.dockerignore"
CONFIG_FILES = {
    "onolys/infra/models.yaml": "/app/config/models.yaml",
    "onolys/infra/routes-base.yaml": "/app/config/routes-base.yaml",
    "onolys/infra/staging/routes.yaml": "/app/config/staging/routes.yaml",
    "onolys/infra/prod/routes.yaml": "/app/config/prod/routes.yaml",
    "onolys/infra/stt_providers.yaml": "/app/config/stt_providers.yaml",
    "onolys/infra/prices.yaml": "/app/config/prices.yaml",
}
BROKEN_ON_PURPOSE = "does-not-exist"


def test_eval_keeps_no_config_copies():
    assert not (REPO / "eval/config").exists()
    assert not (REPO / "eval/backend/prices.yaml").exists()
    for path in CONFIG_FILES:
        assert (REPO / path).is_file()


def test_staging_config_defines_three_tiers_and_the_forced_failure_preset():
    registry = load_registry(ROUTES_YAML, env={})
    tiers = {"cheap", "mid", "strong"}
    assert set(registry.raw_routes) == tiers
    presets = registry.presets
    assert set(presets["claude"].routes) == tiers
    assert all(BROKEN_ON_PURPOSE in route["litellm_id"]
               for route in presets["test-broken-llm"].routes.values())


def test_route_litellm_ids_exist_in_models_yaml():
    models = yaml.safe_load(MODELS_YAML.read_text())["models"]
    known = {f"{m['provider']}/{tier}" for m in models.values() for tier in m["tiers"]}
    registry = load_registry(ROUTES_YAML, env={})
    routes = list(registry.raw_routes.values())
    for preset in registry.presets.values():
        routes += [r for r in preset.routes.values() if "litellm_id" in r]
    ids = {r["litellm_id"] for r in routes if BROKEN_ON_PURPOSE not in r["litellm_id"]}
    assert ids and ids <= known, f"routes use ids missing from models.yaml: {ids - known}"


def test_dockerfile_copies_the_config_files_and_sets_prices_path():
    code = re.sub(r"^\s*#.*$", "", DOCKERFILE.read_text(), flags=re.M)
    for src, dest in CONFIG_FILES.items():
        assert f"COPY {src} {dest}" in code
    assert "COPY eval/config" not in code and "prices.yaml eval/backend" not in code
    assert "PRICES_FILE=/app/config/prices.yaml" in code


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
    assert {"onolys/api", "onolys/engine", "eval/core", "eval/backend"} <= members
    copied = set(re.findall(r"^COPY\s+(\S+)/pyproject\.toml\s", code, re.M))
    assert copied == members, f"Dockerfile manifests drifted from workspace: {copied ^ members}"
    for member in members:
        assert f"COPY {member}/pyproject.toml {member}/pyproject.toml" in code

    copy_sources = set(re.findall(r"^COPY\s+(?:--\S+\s+)?(\S+)", code, re.M))
    assert "protocols" not in copy_sources
    assert not any(path.startswith("docs/contracts") for path in copy_sources)
    eval_manifests = {f"{m}/pyproject.toml" for m in members if m.startswith("eval/")}
    eval_sources = {path for path in copy_sources if path == "eval" or path.startswith("eval/")}
    assert eval_sources == eval_manifests | {"eval/core/src", "eval/backend/src"}
    assert not re.search(r"\bapt-get install[^\n]*\bgit\b", code)


def test_dockerignore_allows_the_config_files():
    lines = set(DOCKERIGNORE.read_text().splitlines())
    for path in CONFIG_FILES:
        assert f"!{path}" in lines
    assert not any("eval/config" in line or "eval/backend/prices" in line for line in lines)


def test_prices_file_is_not_packaged():
    assert "prices.yaml" not in (REPO / "eval/backend/pyproject.toml").read_text()
    assert PRICES_YAML.is_file() and isinstance(PRICES_YAML, Path)


PREP_TOOLS = ("convert", "fetch.py", "upload.py", "cli.py", "__main__.py")


def test_image_drops_dataset_prep_tools_the_service_never_imports():
    code = re.sub(r"^\s*#.*$", "", DOCKERFILE.read_text(), flags=re.M)
    for tool in PREP_TOOLS:
        assert re.search(rf"rm -rf [^\n]*\b{re.escape(tool)}\b", code), tool
    assert "/opt/venv/bin/onolys-eval" in code


def test_service_runs_without_the_dataset_prep_tools():
    import subprocess
    import sys
    script = (
        "import importlib.abc, sys\n"
        "class Block(importlib.abc.MetaPathFinder):\n"
        "    def find_spec(self, name, path=None, target=None):\n"
        "        if name.split('.')[:2] in (['onolys_eval', 'convert'], ['onolys_eval', 'fetch'],\n"
        "                                    ['onolys_eval', 'upload'], ['onolys_eval', 'cli']):\n"
        "            raise ImportError(name)\n"
        "sys.meta_path.insert(0, Block())\n"
        "import onolys_eval_backend.app\n"
        "from onolys_eval.manifest import PublishedManifest\n"
        "assert PublishedManifest.model_fields\n"
    )
    done = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
