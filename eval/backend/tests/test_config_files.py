"""Eval has no config copies: models, routes, stt providers and prices live once in onolys/infra."""

import re
import tomllib
from pathlib import Path

import yaml
from helpers.paths import INFRA, MODELS_YAML, PRICES_YAML, ROUTES_YAML

REPO = INFRA.parents[1]
DOCKERFILE = REPO / "eval/backend/Dockerfile"
DOCKERIGNORE = REPO / "eval/backend/Dockerfile.dockerignore"
FOUR_FILES = {
    "onolys/infra/models.yaml": "/app/config/models.yaml",
    "onolys/infra/staging/routes.yaml": "/app/config/staging/routes.yaml",
    "onolys/infra/staging/stt_providers.yaml": "/app/config/staging/stt_providers.yaml",
    "onolys/infra/prices.yaml": "/app/config/prices.yaml",
}
BROKEN_ON_PURPOSE = "does-not-exist"


def test_eval_keeps_no_config_copies():
    assert not (REPO / "eval/config").exists()
    assert not (REPO / "eval/backend/prices.yaml").exists()
    for path in FOUR_FILES:
        assert (REPO / path).is_file()


def test_staging_config_defines_three_tiers_and_the_forced_failure_preset():
    data = yaml.safe_load(ROUTES_YAML.read_text())
    tiers = {"cheap", "mid", "strong"}
    assert {name for name in data if not name.startswith("_") and name != "presets"} == tiers
    presets = data["presets"]
    assert set(presets["claude"]["routes"]) == tiers
    assert all(BROKEN_ON_PURPOSE in preset["litellm_id"]
               for preset in presets["test-broken-llm"]["routes"].values())


def test_route_litellm_ids_exist_in_models_yaml():
    models = yaml.safe_load(MODELS_YAML.read_text())["models"]
    known = {f"{m['provider']}/{tier}" for m in models.values() for tier in m["tiers"]}
    data = yaml.safe_load(ROUTES_YAML.read_text())
    routes = [r for r in data.values() if isinstance(r, dict) and "litellm_id" in r]
    for preset in data["presets"].values():
        routes += [r for r in preset["routes"].values() if "litellm_id" in r]
    ids = {r["litellm_id"] for r in routes if BROKEN_ON_PURPOSE not in r["litellm_id"]}
    assert ids and ids <= known, f"routes use ids missing from models.yaml: {ids - known}"


def test_dockerfile_copies_the_four_files_and_sets_prices_path():
    code = re.sub(r"^\s*#.*$", "", DOCKERFILE.read_text(), flags=re.M)
    for src, dest in FOUR_FILES.items():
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


def test_dockerignore_allows_the_four_files():
    lines = set(DOCKERIGNORE.read_text().splitlines())
    for path in FOUR_FILES:
        assert f"!{path}" in lines
    assert not any("eval/config" in line or "eval/backend/prices" in line for line in lines)


def test_prices_file_is_not_packaged():
    assert "prices.yaml" not in (REPO / "eval/backend/pyproject.toml").read_text()
    assert PRICES_YAML.is_file() and isinstance(PRICES_YAML, Path)
