import pytest
from helpers.settings import settings_from_env
from onolys_engine import ConfigError

pytestmark = pytest.mark.unit

DEPLOYED = {"ENV": "prod", "UID_HMAC_KEY": "k", "GCP_PROJECT": "p",
            "REGION": "r", "AUTH_PROJECT": "p", "SESSION_BUCKET": "b",
            "TASKS_QUEUE": "q", "TASKS_SA": "sa", "WORKER_URL": "https://worker.example",
            "VOICE_URL": "wss://voice.example"}  # fmt: skip


def test_defaults_local():
    s = settings_from_env({"ENV": "local"})
    assert (s.env, s.service_mode, s.adapters) == ("local", "combined", "stub")
    assert (s.session_cap_month, s.ai_cap_month) == (10, 5)
    assert s.session_bucket == ""
    assert s.app_base_url == ""


def test_non_local_defaults_are_api_real():
    s = settings_from_env({**DEPLOYED, "ENV": "staging"})
    assert (s.service_mode, s.adapters) == ("api", "real")


def test_csv_flag_and_revision_parsing():
    s = settings_from_env({
        "ENV": "local", "CORS_ORIGINS": "https://a.com, https://b.com ,",
        "ENABLED_EXTRA_PRESETS": "fast, slow,", "K_REVISION": "local-123",
        "AI_MIC_GATE": " yes ",
    })  # fmt: skip
    assert s.cors_origins == ("https://a.com", "https://b.com")
    assert s.extra_presets == ("fast", "slow")
    assert s.revision == "local-123"
    assert s.ai_mic_gate is True


def test_env_is_required():
    """An unset ENV must not silently mean local (fake auth, no /tasks OIDC)."""
    with pytest.raises(ConfigError, match="ENV is required"):
        settings_from_env({})


def test_bad_scalar_value():
    with pytest.raises(ConfigError, match="SESSION_CAP_MONTH"):
        settings_from_env({"ENV": "local", "SESSION_CAP_MONTH": "many"})


@pytest.mark.parametrize("env", ["local", "test", "staging", "prod"])
@pytest.mark.parametrize("url", ["https://app.onolys.com", "http://localhost:5173"])
def test_app_base_url_is_an_https_app_origin(env, url):
    """http://localhost is for local and test only; every other origin must be a known app host."""
    environ = {**DEPLOYED, "ENV": env, "APP_BASE_URL": url}
    if env in ("local", "test") or url.startswith("https://"):
        assert settings_from_env(environ).app_base_url == url
    else:
        with pytest.raises(ConfigError, match="APP_BASE_URL"):
            settings_from_env(environ)


@pytest.mark.parametrize("url", [
    "app.onolys.com", "http://app.onolys.com", "https://evil.example",
    "https://app.onolys.com.evil.example", "https://user@app.onolys.com",
    "https://app.onolys.com/auth/action", "https://app.onolys.com?next=evil",
    "https://app.onolys.com:8443", "https://app.onolys.com\\evil", " https://app.onolys.com",
    "http://localhost:99999",
])  # fmt: skip
def test_app_base_url_rejects_invalid_origin(url):
    with pytest.raises(ConfigError, match="APP_BASE_URL"):
        settings_from_env({"ENV": "test", "APP_BASE_URL": url})


@pytest.mark.parametrize("override,match", [
    ({"ENV": "local", "K_SERVICE": "onolys-api"}, "Cloud Run"),
    ({"UID_HMAC_KEY": ""}, "UID_HMAC_KEY"),
    ({"SERVICE_MODE": "api", "SESSION_BUCKET": ""}, "SESSION_BUCKET"),
    ({"SERVICE_MODE": "worker", "SESSION_BUCKET": ""}, "SESSION_BUCKET"),
    ({"SERVICE_MODE": "api", "WORKER_URL": ""}, "WORKER_URL"),
    ({"SERVICE_MODE": "worker", "TASKS_QUEUE": ""}, "TASKS_QUEUE"),
    ({"SERVICE_MODE": "api", "VOICE_URL": ""}, "VOICE_URL"),
    ({"VOICE_URL": "ws://voice.example"}, "VOICE_URL"),
    ({"STT_TIME_LIMIT_S": "1"}, "STT_TIME_LIMIT_S"),
    ({"AI_WARN_SECONDS": "600"}, "AI_WARN_SECONDS"),
])
def test_invalid_deployed_configuration_is_refused(override, match):
    with pytest.raises(ConfigError, match=match):
        settings_from_env({**DEPLOYED, **override})


@pytest.mark.parametrize(("mode", "bucket"), [("api", "b"), ("worker", "b"), ("voice", "")])
def test_deployed_service_complete_configuration(mode, bucket):
    settings = settings_from_env({**DEPLOYED, "SERVICE_MODE": mode, "SESSION_BUCKET": bucket})
    assert settings.service_mode == mode
    assert settings.session_bucket == bucket


@pytest.mark.parametrize("env", ["staging", "prod"])
@pytest.mark.parametrize("adapters", ["real", "stub"])
def test_combined_mode_is_local_only(env, adapters):
    with pytest.raises(ConfigError, match="SERVICE_MODE=combined requires ENV=local or test"):
        settings_from_env({
            **DEPLOYED, "ENV": env, "SERVICE_MODE": "combined", "ADAPTERS": adapters,
        })
