import json

import pytest
from helpers.config import ROUTES_FILE

from onolys_engine.implementation.core.presets import list_presets
from onolys_engine.implementation.llm.routes import (
    Preset,
    RouteRegistry,
    load_registry,
    resolve_preset,
)
from onolys_engine.implementation.utils.errors import ConfigError, InputError


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.delenv("ROUTES_FILE", raising=False)
    monkeypatch.delenv("DEFAULT_PRESET", raising=False)


def test_staging_catalog_uses_effective_models_and_explicit_prod():
    registry = load_registry(ROUTES_FILE, env={})
    catalog = {info.name: info for info in list_presets(registry, "claude")}
    assert {"default", "claude", "test-broken-llm", "test-broken-tiers"} == set(catalog)
    assert catalog["claude"].prod is True
    assert catalog["default"].prod is False
    for name, info in catalog.items():
        routes, _ = resolve_preset(name, registry)
        assert info.models == {route: model.litellm_id for route, model in routes.items()}
    assert catalog["default"].models != catalog["test-broken-llm"].models


def test_catalog_needs_a_routes_file():
    with pytest.raises(ConfigError, match="ROUTES_FILE"):
        list_presets()


def test_prod_name_uses_env_and_default_fallback(monkeypatch):
    registry = load_registry(ROUTES_FILE, env={})
    assert [info.name for info in list_presets(registry) if info.prod] == ["default"]
    monkeypatch.setenv("DEFAULT_PRESET", "claude")
    assert [info.name for info in list_presets(registry) if info.prod] == ["claude"]
    assert [info.name for info in list_presets(registry, "default") if info.prod] == ["default"]
    monkeypatch.setenv("DEFAULT_PRESET", "")
    assert [info.name for info in list_presets(registry) if info.prod] == ["default"]


def test_catalog_resolves_route_overrides_and_contains_no_key_material(monkeypatch):
    monkeypatch.setenv("PRIVATE_PROVIDER_KEY", "secret-key-value")
    registry = RouteRegistry(
        raw_routes={
            "base": {"litellm_id": "provider/base", "api_key_env": "PRIVATE_PROVIDER_KEY",
                     "extra_params": {"api_key": "inline-secret"}},
            "other": {"litellm_id": "provider/other"},
        },
        presets={
            "default": Preset(routes={}),
            "custom": Preset(
                routes={"base": {"litellm_id": "provider/override"}},
                extra={"stt": "google_chirp3"},
            ),
            "test-failure": Preset(routes={}),
        },
    )
    catalog = {info.name: info for info in list_presets(registry, "custom")}
    assert catalog["custom"].models == {
        "base": "provider/override", "other": "provider/other",
    }
    assert catalog["default"].models["base"] == "provider/base"
    assert catalog["custom"].extra == {"stt": "google_chirp3"} and catalog["default"].extra == {}
    assert "test-failure" in catalog
    serialized = json.dumps([info.model_dump() for info in catalog.values()])
    for forbidden in ("PRIVATE_PROVIDER_KEY", "secret-key-value", "inline-secret", "api_key"):
        assert forbidden not in serialized
    assert registry.raw_routes["base"]["litellm_id"] == "provider/base"


def test_catalog_rejects_an_unknown_selected_preset():
    with pytest.raises(InputError, match="unknown preset"):
        list_presets(load_registry(ROUTES_FILE, env={}), "missing")


def test_catalog_lists_the_default_preset_and_key_env_names_outside_dumps():
    registry = RouteRegistry(
        raw_routes={"task": {"litellm_id": "provider/model", "api_key_env": "SOME_KEY"}},
        presets={"custom": Preset(routes={}), "default": Preset(routes={})},
    )
    catalog = {info.name: info for info in list_presets(registry, None)}
    assert set(catalog) == {"custom", "default"} and catalog["default"].prod
    assert catalog["custom"].api_key_envs == ["SOME_KEY"]
    assert "api_key_envs" not in catalog["custom"].model_dump()
