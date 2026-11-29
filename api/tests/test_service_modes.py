"""The real app keeps each service's routes and startup responsibilities."""

import httpx
import pytest
from fastapi.testclient import TestClient
from helpers.config import CONFIG_ROOT
from onolys_engine import ConfigError
from starlette.websockets import WebSocketDisconnect

from onolys_api.app import create_app
from onolys_api.constants import KINDS
from onolys_api.tasks.queue import InProcessQueue


@pytest.mark.parametrize("mode", ["api", "worker", "combined", "voice"])
@pytest.mark.parametrize("env", ["local", "test"])
async def test_service_routes_and_runner(mode, env, settings, blobs, db_factory):
    app = create_app(
        settings.model_copy(update={"service_mode": mode, "env": env}),
        db=db_factory(blobs), blobs=blobs,
    )
    public = mode != "voice"
    worker = mode in {"worker", "combined"}
    assert hasattr(app.state, "runner") == worker
    assert hasattr(app.state, "auth_email") == public
    relay = mode in {"combined", "voice"}
    assert hasattr(app.state, "voice_adapter") == relay
    if mode == "combined":
        assert app.state.voice_adapter is app.state.adapters.voice
    assert isinstance(getattr(app.state, "queue", None), InProcessQueue) == (mode == "combined")
    if worker:
        assert set(app.state.runner.handlers) == set(KINDS)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t",
    ) as client:
        health = await client.get("/v1/healthz")
        assert health.status_code == 200
        assert health.json()["service_mode"] == mode
        # Every public router group remains mounted on worker as well as API/combined.
        for path in (
            "/api-key", "/sessions", "/sessions/s/audio", "/sessions/s/rating",
            "/sessions/s/speakers", "/sessions/s/transcript", "/sessions/s/runs",
            "/runs/r", "/usage", "/upload-limits", "/scenarios", "/interviews/i",
        ):
            response = await client.get("/v1" + path)
            assert (response.status_code != 404) == public, (mode, path, response.text)
        email = await client.post("/v1/auth/email/password-reset", json={})
        assert (email.status_code != 404) == public
        docs = await client.get("/v1/docs")
        assert docs.status_code == (200 if public else 404)
        # Bad signed URLs still reach signature validation rather than a shadowing route.
        blobs.put_bytes("sample", b"audio", "audio/wav")
        signed = await client.get(blobs.signed_read_url("sample"))
        assert signed.status_code == (200 if public else 404)
        if public:
            assert signed.content == b"audio"
        unsigned = await client.get("/v1/_fake_blob/missing?m=GET&exp=1&sig=bad")
        assert unsigned.status_code == (403 if public else 404)
        task = await client.post(
            "/tasks/validate", json={"kind": "run", "uid": "u", "sid": "s"},
        )
        assert task.status_code == (422 if worker else 404)
        sweep = await client.post("/tasks/sweep")
        assert sweep.status_code == (200 if worker else 404)
        schema = app.openapi()
        assert not any(path.startswith("/tasks/") for path in schema["paths"])

    # A missing Origin is refused by the actual relay before any provider connection.
    with TestClient(app) as client, pytest.raises(WebSocketDisconnect) as closed:
        with client.websocket_connect("/v1/voice/i"):
            pytest.fail("unauthorized socket accepted")
    assert closed.value.code == (4403 if relay else 1000)


def test_staging_combined_preview_keeps_relay_disabled(settings, blobs, db_factory):
    app = create_app(
        settings.model_copy(update={
            "service_mode": "combined", "env": "staging", "pr_preview": True,
        }),
        db=db_factory(blobs), blobs=blobs,
    )
    assert hasattr(app.state, "runner")
    assert hasattr(app.state, "auth_email")
    assert not hasattr(app.state, "voice_adapter")
    with TestClient(app) as client:
        assert client.get("/v1/scenarios").status_code == 401
        assert client.get("/tasks/sweep").status_code == 405
        with pytest.raises(WebSocketDisconnect) as closed:
            with client.websocket_connect("/v1/voice/i"):
                pytest.fail("staging preview must not mount a relay")
    assert closed.value.code == 1000


@pytest.mark.parametrize("mode", ["api", "worker", "combined", "voice"])
def test_real_mode_preset_loading(mode, settings, blobs, db_factory, tmp_path):
    settings = settings.model_copy(update={
        "service_mode": mode, "adapters": "real",
        "routes_file": str(tmp_path / "missing-routes.yaml"),
    })
    if mode == "voice":
        create_app(settings, db=db_factory(blobs), blobs=blobs)
    else:
        with pytest.raises(FileNotFoundError):
            create_app(settings, db=db_factory(blobs), blobs=blobs)


@pytest.mark.parametrize("mode", ["api", "worker", "combined"])
def test_deployed_runner_requires_preset_keys(mode, settings, blobs, db_factory, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    settings = settings.model_copy(update={
        "service_mode": mode, "adapters": "real", "env": "staging",
        "routes_file": str(CONFIG_ROOT / "staging/routes.yaml"),
    })
    if mode == "api":
        # The public API loads valid routes, without constructing worker providers.
        create_app(settings, db=db_factory(blobs), blobs=blobs)
    else:
        with pytest.raises(ConfigError, match="not set"):
            create_app(settings, db=db_factory(blobs), blobs=blobs)


@pytest.mark.parametrize("mode", ["api", "worker", "combined", "voice"])
@pytest.mark.parametrize("override_blobs", [False, True])
def test_injected_db_owns_the_clients_without_constructing_defaults(
    mode, override_blobs, settings, blobs, tmp_path, db_factory, monkeypatch
):
    from onolys_api import app as app_module
    from onolys_api import factory as factory_module
    from onolys_api.data.local_blobs import LocalBlobStore

    db = db_factory(blobs)
    override = LocalBlobStore(tmp_path / "override") if override_blobs else None

    def unexpected_default(*args, **kwargs):
        pytest.fail("an injected Db must supply the database and blob clients")

    monkeypatch.setattr(app_module, "build_db", unexpected_default)
    monkeypatch.setattr(factory_module, "blobs_from_settings", unexpected_default)
    app = create_app(settings.model_copy(update={"service_mode": mode}), db=db, blobs=override)
    assert app.state.db.client is db.client
    assert app.state.db.blobs is (override if override_blobs else blobs)
    if not override_blobs:
        assert app.state.db is db
    if mode in ("worker", "combined"):
        assert app.state.runner.db is app.state.db
