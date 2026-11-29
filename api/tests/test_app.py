"""App startup wiring: what `create_app` builds (or refuses) for a given configuration."""

import httpx
import pytest
from helpers.config import CONFIG_ROOT
from helpers.settings import settings_from_env
from onolys_engine import ConfigError
from test_config import DEPLOYED, PREVIEW

from onolys_api.config import Settings

pytestmark = pytest.mark.unit


def test_normal_startup_allows_missing_app_base_url(monkeypatch, db_factory, blobs):
    from onolys_api.app import create_app

    monkeypatch.setenv("ENV", "test")
    monkeypatch.delenv("APP_BASE_URL", raising=False)
    assert create_app(db=db_factory(blobs), blobs=blobs).state.settings.app_base_url == ""


def test_staging_startup_without_resend_key(*, db_factory):
    from onolys_api.app import create_app
    from onolys_api.data.local_blobs import LocalBlobStore

    s = settings_from_env({
        **DEPLOYED,
        "ENV": "staging",
        "ADAPTERS": "stub",
        "APP_BASE_URL": "https://onolys-staging-app.web.app",
    })
    blobs = LocalBlobStore()
    app = create_app(s, db=db_factory(blobs), blobs=blobs)
    assert app.state.settings.resend_api_key == ""


def _api_real_settings():
    cfg = CONFIG_ROOT
    return Settings(
        env="test", service_mode="api", adapters="real", git_sha="x",
        routes_file=str(cfg / "staging" / "routes.yaml"),
    )


def test_api_mode_real_adapters_bad_llm_override_fails_startup(monkeypatch, blobs, *, db_factory):
    from onolys_api.app import create_app

    monkeypatch.setenv("MODELS_FILE", str(CONFIG_ROOT / "models.yaml"))
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("LLM_MODEL", "nope")
    with pytest.raises(ConfigError):
        create_app(_api_real_settings(), db=db_factory(blobs), blobs=blobs)


def test_api_mode_real_adapters_valid_or_unset_llm_override_starts_without_keys(monkeypatch, blobs, *, db_factory):
    from onolys_api.app import create_app

    monkeypatch.setenv("MODELS_FILE", str(CONFIG_ROOT / "models.yaml"))
    for k in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    create_app(_api_real_settings(), db=db_factory(blobs), blobs=blobs)
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("LLM_MODEL", "claude-sonnet-5-5")
    create_app(_api_real_settings(), db=db_factory(blobs), blobs=blobs)


async def test_preview_starts_with_in_process_tasks_and_idp(blobs, *, db_factory):
    from onolys_api.app import create_app
    from onolys_api.tasks.queue import InProcessQueue

    settings = settings_from_env(PREVIEW)
    app = create_app(settings, db=db_factory(blobs), blobs=blobs)
    assert isinstance(app.state.queue, InProcessQueue)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://preview"
    ) as client:
        assert (await client.get("/v1/healthz")).status_code == 200
