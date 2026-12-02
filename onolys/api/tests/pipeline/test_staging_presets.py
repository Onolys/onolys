"""Staging-only forced-failure presets: config only, no code hooks."""

import pytest
import yaml
from helpers.config import CONFIG_ROOT
from helpers.settings import settings_from_env
from onolys_engine import ConfigError, list_presets

from onolys_api.pipeline.presets import PresetResolver, UnknownPreset
from onolys_api.utils.config import Settings

pytestmark = pytest.mark.unit

STAGING = CONFIG_ROOT / "staging/routes.yaml"
PROD = CONFIG_ROOT / "prod/routes.yaml"
BROKEN = ("test-broken-llm",)
ALL = ("cheap", "mid", "strong")


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for v in (
        "ROUTES_FILE", "DEFAULT_PRESET",
    ):  # fmt: skip
        monkeypatch.delenv(v, raising=False)


@pytest.fixture(scope="module")
def staging():
    return {p.name: p for p in list_presets(STAGING)}


def test_staging_registers_the_broken_preset(staging):
    assert set(BROKEN) <= set(staging) and "default" in staging


def test_broken_llm_points_every_route_at_a_missing_model(staging):
    routes, good = staging["test-broken-llm"].models, staging["default"].models
    for name in ALL:
        assert routes[name] != good[name]
        assert "does-not-exist" in routes[name]


def test_default_preset_on_staging_is_unbroken(staging):
    assert not any("does-not-exist" in m for m in staging["default"].models.values())


def test_prod_routes_contain_neither_preset():
    names = {p.name for p in list_presets(PROD)}
    assert not set(BROKEN) & names
    text = PROD.read_text()
    assert "test-broken" not in text and "does-not-exist" not in text


def test_runs_preset_check_accepts_staging_presets_and_prod_rejects(tmp_path):
    """POST /runs {preset} and POST /sessions share PresetResolver (registry keys = allowlist)."""
    stg = PresetResolver(Settings(env="staging", routes_file=str(STAGING)))
    for name in BROKEN:
        assert stg.resolve(name, "en")[0] == name
    prod = PresetResolver(Settings(env="prod", routes_file=str(PROD)))
    for name in BROKEN:
        with pytest.raises(UnknownPreset):
            prod.resolve(name, "en")


def test_staging_yaml_has_no_secrets():
    data = yaml.safe_load(STAGING.read_text())
    assert "sk-" not in STAGING.read_text() and "presets" in data


# ---- public preset allowlist ---------------------------------------------------


def _resolver(env, **kw):
    return PresetResolver(Settings(env=env, routes_file=str(STAGING), **kw))


def test_public_users_get_only_default_preset():
    r = _resolver("prod")
    assert r.resolve(None, "en")[0] == "default"
    assert r.resolve("default", "en")[0] == "default"
    for name in ("claude", "test-broken-llm"):
        with pytest.raises(UnknownPreset, match="not available"):
            r.resolve(name, "en")


def test_test_presets_only_outside_prod():
    assert _resolver("staging").resolve("test-broken-llm", "en")[0] == "test-broken-llm"
    with pytest.raises(UnknownPreset):
        _resolver("staging").resolve("claude", "en")


def test_extra_presets_flag_enables_claude():
    r = _resolver("prod", extra_presets=("claude",))
    assert r.resolve("claude", "en")[0] == "claude"


def test_extra_presets_env_parsed_and_unknown_name_fails_fast():
    s = settings_from_env({"APP_BASE_URL": "https://app.onolys.com", "ENV": "test", "ENABLED_EXTRA_PRESETS": "claude, other"})
    assert s.extra_presets == ("claude", "other")
    assert settings_from_env({"APP_BASE_URL": "https://app.onolys.com", "ENV": "test"}).extra_presets == ()
    with pytest.raises(ConfigError, match="nope"):
        _resolver("test", extra_presets=("nope",)).check_keys({})


def test_enabled_preset_missing_key_fails_in_staging_warns_locally(caplog):
    both = {"GEMINI_API_KEY": "k", "ANTHROPIC_API_KEY": "k"}
    # The staging default routes text steps through Claude, so the default preset needs its key.
    with pytest.raises(ConfigError, match="ANTHROPIC_API_KEY"):
        _resolver("staging").check_keys({"GEMINI_API_KEY": "k"})
    with pytest.raises(ConfigError, match="ANTHROPIC_API_KEY"):
        _resolver("staging", extra_presets=("claude",)).check_keys({"GEMINI_API_KEY": "k"})
    _resolver("staging").check_keys(both)
    _resolver("test", extra_presets=("claude",)).check_keys({"GEMINI_API_KEY": "k"})
    assert [r.fields["reason"] for r in caplog.records if hasattr(r, "fields")] == ["ANTHROPIC_API_KEY"]


def test_public_preset_catalog_uses_core_metadata_and_filters_test_presets():
    prod = _resolver("prod", default_preset="claude", extra_presets=("default",))
    catalog = prod.presets()
    assert {p.name for p in catalog} == {"default", "claude"}
    assert {p.name for p in catalog if p.prod} == {"claude"}
    assert all(p.models and all(isinstance(m, str) for m in p.models.values()) for p in catalog)
    assert set(BROKEN) <= {p.name for p in _resolver("staging").presets()}


def test_max_audio_s_comes_only_from_the_provider_entry(tmp_path):
    (tmp_path / "env").mkdir(exist_ok=True)
    (tmp_path / "env" / "routes.yaml").write_text("presets:\n  default: {routes: {}}\n", encoding="utf-8")
    (tmp_path / "stt_providers.yaml").write_text(
        "providers:\n  a: {provider: p, model: m, max_audio_s: 90}\n  b: {provider: p, model: n}\n"
        "default: a\nby_language: {}\n",
        encoding="utf-8",
    )
    presets = PresetResolver(Settings(env="test", routes_file=str(tmp_path / "env" / "routes.yaml")))
    assert presets.max_audio_s("p", "m") == 90
    with pytest.raises(ConfigError, match="no max_audio_s"):
        presets.max_audio_s("p", "n")
    with pytest.raises(ConfigError, match="no stt provider entry"):
        presets.max_audio_s("p", "other")
