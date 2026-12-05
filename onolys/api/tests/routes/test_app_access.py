"""The `app_access` gate on user routes and the voice socket, against the emulators."""

import pytest
import websockets
from helpers.auth import bearer, emulator_token
from helpers.flags import reset_flag_cache
from helpers.voice import serve

from routes.test_voice_websocket import ORIGIN, Env


def alice():
    return bearer(emulator_token("alice"))


@pytest.fixture
def closed(app):
    """The seeded app with the `app_access` doc removed."""
    app.state.db.client.collection("feature_flags").document("app_access").delete()
    reset_flag_cache(app)
    return app


async def test_me_still_answers_with_app_access_false(closed, client):
    r = await client.get("/v1/me", headers=alice())
    assert r.status_code == 200
    assert r.json()["flags"]["app_access"] is False


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "/v1/sessions", None),
        ("POST", "/v1/sessions", {}),
        ("GET", "/v1/usage", None),
        ("GET", "/v1/scenarios", None),
        ("POST", "/v1/interviews", {"scenario_id": "x"}),
    ],
)
async def test_user_routes_refuse_an_unlisted_user(closed, client, method, path, body):
    r = await client.request(method, path, headers=alice(), json=body)
    assert r.status_code == 403
    assert r.json()["details"][0]["code"] == "no_access"


async def test_healthz_is_unaffected(closed, client):
    assert (await client.get("/v1/healthz")).status_code == 200


async def test_tasks_routes_are_not_gated_by_app_access(closed, client):
    r = await client.post("/tasks/validate", json={}, headers=alice())
    assert "no_access" not in r.text


async def test_email_routes_are_not_gated_by_app_access(closed, client):
    r = await client.post("/v1/auth/email/verification", headers=alice())
    assert "no_access" not in r.text


@pytest.mark.parametrize("mode", ["combined", "voice"])
async def test_voice_socket_closes_403_without_access(tmp_path, mode, *, db_factory):
    env = Env(tmp_path, db_factory=db_factory, service_mode=mode)
    env.db.client.collection("feature_flags").document("app_access").delete()
    reset_flag_cache(env.app)
    env.interview()
    token = emulator_token("alice")
    async with serve(env.app) as base:
        with pytest.raises(websockets.InvalidStatus) as rejected:
            await websockets.connect(
                f"{base}/v1/voice/i1", origin=ORIGIN, subprotocols=["onolys-voice", f"firebase.{token}"]
            )
        assert rejected.value.response.status_code == 403
    assert env.voice.opened == []
