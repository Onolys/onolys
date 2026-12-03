"""Explicit native settings validate deployments without product service requirements."""

import pytest
from pydantic import ValidationError
from pydantic_settings import BaseSettings

from onolys_eval_backend.config import EvalConfig

VALUES = {
    "ENV": "staging", "GCP_PROJECT": "onolys-test", "REGION": "europe-west1",
    "AUTH_PROJECT": "onolys-test", "SESSION_BUCKET": "sessions-eval",
    "TASKS_QUEUE": "eval-runs",
    "TASKS_SA": "tasks@onolys-test.iam.gserviceaccount.com",
    "WORKER_URL": "https://worker.example", "TASKS_OIDC_AUDIENCE": "https://worker.example",
    "UID_HMAC_KEY": "test-hmac-key",
    "BLOB_SIGNER_EMAIL": "api@onolys-test.iam.gserviceaccount.com",
    "CORS_ORIGINS": "https://eval.example", "MAX_PER_PROVIDER": "2",
    "DATASETS_BUCKET": "datasets", "ALLOWED_EMAILS": "a@example.com",
    "ROUTES_FILE": "config/staging/routes.yaml", "DEFAULT_PRESET": "configured-prod",
    "PROD_ROUTES_FILE": "config/prod/routes.yaml",
}


@pytest.fixture(autouse=True)
def no_ambient_routes_file(monkeypatch):
    """Config tests pass every setting as an argument; the suite-wide engine ROUTES_FILE must not fill gaps."""
    monkeypatch.delenv("ROUTES_FILE", raising=False)


def test_native_settings_use_worker_audience_without_product_credentials():
    config = EvalConfig(**VALUES)
    assert isinstance(config, BaseSettings)
    assert config.task_audience == VALUES["WORKER_URL"]
    assert config.auth_project == VALUES["AUTH_PROJECT"]
    assert config.environment == "staging" and config.project == "onolys-test"
    assert config.default_preset == "configured-prod"


@pytest.mark.parametrize("name", [
    "ENV", "REGION", "SESSION_BUCKET", "WORKER_URL", "TASKS_QUEUE",
    "TASKS_SA", "DATASETS_BUCKET", "AUTH_PROJECT", "GCP_PROJECT", "TASKS_OIDC_AUDIENCE",
    "ROUTES_FILE", "DEFAULT_PRESET", "UID_HMAC_KEY", "ALLOWED_EMAILS",
])
def test_missing_cloud_setting_fails_closed(name):
    env = {key: value for key, value in VALUES.items() if key != name}
    with pytest.raises(ValidationError, match=name):
        EvalConfig(**env)


def test_prod_routes_default_to_the_image_file_and_can_be_overridden(monkeypatch):
    monkeypatch.delenv("PROD_ROUTES_FILE", raising=False)
    required = {key: value for key, value in VALUES.items() if key != "PROD_ROUTES_FILE"}
    assert EvalConfig(**required).prod_routes_file == "/app/config/prod/routes.yaml"
    monkeypatch.setenv("PROD_ROUTES_FILE", "/tmp/reviewed-prod/routes.yaml")
    assert EvalConfig(**required).prod_routes_file == "/tmp/reviewed-prod/routes.yaml"
    assert EvalConfig(**VALUES).prod_routes_file == VALUES["PROD_ROUTES_FILE"]


def test_reads_the_environment_and_keyword_arguments_win(monkeypatch):
    for name, value in VALUES.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("MAX_PER_PROVIDER", "3")
    config = EvalConfig()
    assert config.max_per_provider == 3 and config.task_audience == VALUES["WORKER_URL"]
    assert config.cors_origins == ("https://eval.example",)
    assert EvalConfig(MAX_PER_PROVIDER="4").max_per_provider == 4
    monkeypatch.delenv("WORKER_URL")
    with pytest.raises(ValidationError, match="WORKER_URL"):
        EvalConfig()


def test_normalizes_allowlist_and_endpoint_slashes():
    config = EvalConfig(**{
        **VALUES, "ALLOWED_EMAILS": " Alice@Example.com, ,alice@example.com, Bob@Example.com ",
        "WORKER_URL": " https://worker.example/// ", "TASKS_OIDC_AUDIENCE": " https://worker.example/ ",
    })
    assert config.allowed_emails == frozenset({"alice@example.com", "bob@example.com"})
    assert config.worker_url == config.task_audience == "https://worker.example"


@pytest.mark.parametrize("bad", ["0", "invalid"])
def test_provider_capacity_must_be_positive(bad):
    assert EvalConfig(**{**VALUES, "MAX_PER_PROVIDER": "1"}).max_per_provider == 1
    with pytest.raises(ValidationError, match="MAX_PER_PROVIDER"):
        EvalConfig(**{**VALUES, "MAX_PER_PROVIDER": bad})


def test_local_blob_directory_uses_supported_shared_factory(tmp_path):
    from onolys_api.external.gcs.local import LocalBlobStore

    from onolys_eval_backend.app import EvalServices

    config = EvalConfig(**{
        **VALUES, "ENV": "local", "SESSION_BUCKET": "", "FAKE_BLOB_DIR": str(tmp_path),
    })
    services = EvalServices(config)
    assert isinstance(services.blobs, LocalBlobStore)
    assert services.blobs.root == tmp_path
    assert services.stt_factory("fixture") is services.stt_factory("fixture")


def test_audit_secret_is_available_without_printing_its_value():
    config = EvalConfig(**VALUES)
    assert config.uid_hmac_key.get_secret_value() == VALUES["UID_HMAC_KEY"]
    assert VALUES["UID_HMAC_KEY"] not in repr(config)


def test_capacity_is_required_from_runtime_environment():
    with pytest.raises(ValidationError, match="MAX_PER_PROVIDER"):
        EvalConfig(**{key: value for key, value in VALUES.items() if key != "MAX_PER_PROVIDER"})
