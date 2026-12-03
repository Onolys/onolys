"""App construction: CORS, injected services and configuration."""

import re
from pathlib import Path

import pytest
from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient
from helpers.app import AUTH, ENV, client
from pydantic import ValidationError

from onolys_eval_backend import create_app
from onolys_eval_backend.config import EvalConfig


def test_api_reference_matches_registered_routes():
    app = create_app(EvalConfig(**ENV))
    reference_path = Path(__file__).resolve().parents[3] / "docs/eval/reference/backend-api.md"
    documented = set(re.findall(
        r"^\| `([A-Z]+)` \| `(/[^ `]+)` \|",
        reference_path.read_text(encoding="utf-8"),
        re.MULTILINE,
    ))
    registered = {
        (method, route.path)
        for route in iter_route_contexts(app.routes)
        for method in route.methods or ()
    }

    assert documented == registered


def test_cors_outermost_for_preflight_and_denials():
    with client() as c:
        response = c.options(
            "/v1/me",
            headers={
                "Origin": "https://eval.example",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )
        assert response.status_code == 200
        for path in ("/v1/me", "/tasks/tick"):
            response = c.get(path, headers={"Origin": "https://eval.example"})
            assert response.status_code == 401
            assert response.headers["access-control-allow-origin"] == "https://eval.example"



def test_unhandled_api_error_is_generic_and_not_cached():
    app = client(services=object()).app
    with TestClient(app, raise_server_exceptions=False) as c:
        response = c.get("/v1/runs", headers={**AUTH, "Origin": "https://eval.example"})

    assert response.status_code == 500
    assert response.text == "Internal Server Error"
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["access-control-allow-origin"] == "https://eval.example"

@pytest.mark.parametrize("origin", ["*", "https://*.example", "null"])
def test_unsafe_cors_rejected(origin):
    with pytest.raises(ValidationError):
        create_app(EvalConfig(**{**ENV, "CORS_ORIGINS": origin}))


def test_config_and_injected_services():
    services = object()
    app = create_app(EvalConfig(**ENV), services=services)
    config = app.state.config
    assert isinstance(config, EvalConfig)
    assert config.datasets_bucket == ENV["DATASETS_BUCKET"]
    assert config.tasks_queue == ENV["TASKS_QUEUE"]
    assert config.tasks_sa == ENV["TASKS_SA"]
    assert config.task_audience == ENV["TASKS_OIDC_AUDIENCE"]
    assert config.default_preset == "configured-prod"
    assert config.routes_file == "/config/routes.yaml"
    assert app.state.services is services


@pytest.mark.parametrize(
    "field",
    [
        "DATASETS_BUCKET",
        "TASKS_QUEUE",
        "TASKS_SA",
        "WORKER_URL",
        "TASKS_OIDC_AUDIENCE",
        "AUTH_PROJECT",
        "SESSION_BUCKET",
        "UID_HMAC_KEY",
        "DEFAULT_PRESET",
        "ROUTES_FILE",
    ],
)
def test_missing_required_config_fails(field):
    with pytest.raises(ValidationError):
        create_app(EvalConfig(**{**ENV, field: " "}))


def test_session_bucket_fails_closed_without_falling_back_to_datasets():
    with pytest.raises(ValidationError, match="SESSION_BUCKET"):
        EvalConfig(**{**ENV, "SESSION_BUCKET": ""})


@pytest.mark.parametrize("bad", ["0", "x"])
def test_eval_config_bad_numbers_fail(bad):
    with pytest.raises(ValidationError):
        EvalConfig(**{**ENV, "MAX_PER_PROVIDER": bad})


def test_app_constructs_without_provider_credentials(monkeypatch):
    for name in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    assert create_app(EvalConfig(**ENV)).state.config.auth_project == ENV["GCP_PROJECT"]


def test_services_accept_native_store_and_shared_blob_injection(tmp_path):
    from onolys_api.external.gcs.local import LocalBlobStore

    from onolys_eval_backend.app import EvalServices

    blobs, repository, queue = LocalBlobStore(tmp_path), object(), object()
    services = EvalServices(EvalConfig(**ENV), blobs=blobs, repository=repository, queue=queue)
    assert services.blobs is blobs and services.queue is queue
    assert services.repository is repository
