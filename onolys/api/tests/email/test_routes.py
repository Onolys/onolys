"""`/v1/auth/email/*` routes."""

import json
import logging
from unittest.mock import Mock

import httpx
import pytest
from firebase_admin import auth
from helpers.auth import bearer as signed_bearer
from helpers.email import BASE, RESET, VERIFY, Env
from helpers.logging import render
from helpers.settings import settings_from_env

from onolys_api.app import create_app
from onolys_api.config import Settings
from onolys_api.email.providers import RecordingSender
from onolys_api.errors import AdapterError

pytestmark = pytest.mark.integration

@pytest.fixture
def env(blobs, auth_emulator, *, db_factory):
    return Env(blobs, auth_emulator, db_factory=db_factory)


async def test_verify_sends_to_account_address_with_configured_host(env):
    async with env.client() as c:
        r = await c.post(
            VERIFY,
            json={"next": "/sessions"},
            headers={**env.bearer(), "Host": "evil.test",
                     "Origin": "https://evil.test", "X-Forwarded-Host": "evil.test"},
        )  # fmt: skip
    assert r.status_code == 202 and r.json() == {}
    [m] = env.sender.messages
    assert m["to"] == env.email
    assert f"{BASE}/auth/action?mode=verifyEmail&oobCode=" in m["text"]
    assert "evil.test" not in m["text"] + m["html"]


async def test_reset_sends_reset_mode(env):
    async with env.client() as c:
        r = await c.post(RESET, json={"email": env.email})
    assert r.status_code == 202 and r.json() == {}
    env.app.state.queue.drain()
    [m] = env.sender.messages
    assert m["to"] == env.email and f"{BASE}/auth/action?mode=resetPassword" in m["text"]


async def test_reset_identical_for_known_repeated_unknown_disabled_and_errors(blobs, auth_emulator, *, db_factory):
    env = Env(blobs, auth_emulator, db_factory=db_factory)
    async with env.client() as c:
        known = await c.post(RESET, json={"email": env.email})
        repeated = await c.post(RESET, json={"email": env.email})
        unknown = await c.post(RESET, json={"email": "nobody@example.org"})
        disabled = await c.post(RESET, json={"email": auth_emulator.email("u3")})
    outs = [known, repeated, unknown, disabled]
    assert {(r.status_code, r.text) for r in outs} == {(202, "{}")}
    env.app.state.queue.drain()
    assert [m["to"] for m in env.sender.messages] == [env.email, env.email]  # unknown/disabled: nothing

    links = auth_emulator.links
    links.password_reset = Mock(side_effect=AdapterError("auth_links_failed"))
    env2 = Env(blobs, auth_emulator, links=links, db_factory=db_factory)
    async with env2.client() as c:
        r = await c.post(RESET, json={"email": env.email})
    env2.app.state.queue.drain()
    assert (r.status_code, r.text) == (202, "{}") and env2.sender.messages == []


async def test_reset_send_failure_after_202_is_only_logged(blobs, caplog, auth_emulator, *, db_factory):
    class Down(RecordingSender):
        def send(self, *a, **k):
            from requests import Timeout

            e = AdapterError("email_send_failed")
            e.provider_status = 500
            raise e from Timeout("private email")

    env = Env(blobs, auth_emulator, sender=Down(), db_factory=db_factory)
    with caplog.at_level(logging.INFO):
        async with env.client() as c:
            r = await c.post(RESET, json={"email": env.email})
        env.app.state.queue.drain()
    assert (r.status_code, r.text) == (202, "{}")
    lines = [json.loads(render(x)) for x in caplog.records if x.name == "onolys_api.events"]
    ev = [d for d in lines if d["message"] == "auth_email"]
    assert ev[0]["outcome"] == "send_failed" and ev[0]["provider_status"] == 500
    assert ev[0]["exc_class"] == "Timeout" and "private email" not in caplog.text


async def test_verify_auth_matrix_and_already_verified(env):
    async with env.client() as c:
        assert (await c.post(VERIFY, json={})).status_code == 401
        r = await c.post(VERIFY, json={}, headers={"X-API-Key": "onolys_x_y"})
        assert r.status_code == 403
        r = await c.post(VERIFY, json={}, headers=env.bearer("u2"))
        assert (r.status_code, r.json()) == (202, {})
        assert env.sender.messages == []
        r = await c.post(VERIFY, json={}, headers=env.bearer())
        assert r.status_code == 202
    assert len(env.sender.messages) == 1


async def test_verify_repeated_within_minute_sends_and_send_failure_503(blobs, auth_emulator, *, db_factory):
    env = Env(blobs, auth_emulator, db_factory=db_factory)
    async with env.client() as c:
        h = env.bearer()
        assert (await c.post(VERIFY, json={}, headers=h)).status_code == 202
        r = await c.post(VERIFY, json={}, headers=h)
    assert r.status_code == 202 and r.json() == {}
    assert len(env.sender.messages) == 2

    class Down(RecordingSender):
        def send(self, *a):
            raise AdapterError("email_send_failed")

    env2 = Env(blobs, auth_emulator, sender=Down(), db_factory=db_factory)
    async with env2.client() as c:
        r = await c.post(VERIFY, json={}, headers=env.bearer())
    assert r.status_code == 503
    assert r.json()["details"] == [
        {"code": "email_unavailable", "message": "Email is temporarily unavailable."}
    ]


async def test_logs_never_contain_email_link_or_code(blobs, caplog, auth_emulator, *, db_factory):
    env = Env(blobs, auth_emulator, db_factory=db_factory)
    with caplog.at_level(logging.DEBUG):
        async with env.client() as c:
            await c.post(VERIFY, json={}, headers=env.bearer())
            await c.post(VERIFY, json={}, headers=env.bearer())
            await c.post(RESET, json={"email": env.email})
            await c.post(RESET, json={"email": "nobody@example.org"})
        env.app.state.queue.drain()
    ours = "\n".join(
        render(r) for r in caplog.records if r.name.split(".")[0] not in {"httpx", "httpcore"}
    )
    assert "auth_email" in ours
    for secret in (env.email, "nobody@example.org", "oobCode",
                   "/auth/action", BASE):  # fmt: skip
        assert secret not in ours
    assert all(code["oobCode"] not in ours for code in auth_emulator.oob_codes())
    reset_lines = [
        json.loads(render(x)) for x in caplog.records
        if x.name == "onolys_api.events" and '"email_kind": "reset"' in render(x)
    ]  # fmt: skip
    assert reset_lines and all("uid_hash" not in d for d in reset_lines)


async def test_app_serves_without_resend_key_and_verify_503(blobs, auth_emulator, *, db_factory):
    settings = Settings(
        env="staging", service_mode="api", auth_project=auth_emulator.project,
        app_base_url=BASE, uid_hmac_key="k", adapters="real", resend_api_key="",
    )  # fmt: skip
    app = create_app(
        settings,
        db=db_factory(blobs),
        blobs=blobs,
        auth_links=auth_emulator.links,
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    ) as c:
        assert (await c.get("/v1/healthz")).status_code == 200
        r = await c.post(VERIFY, json={}, headers=signed_bearer(auth_emulator.token("u1")))
        assert r.status_code == 503
        assert r.json()["details"][0]["code"] == "email_unavailable"
        r = await c.post(RESET, json={"email": auth_emulator.email()})
        assert (r.status_code, r.text) == (202, "{}")


async def test_already_verified_sends_nothing_until_account_becomes_unverified(env, auth_emulator):
    auth.update_user(auth_emulator.uid("u1"), email_verified=True, app=auth_emulator.app)
    async with env.client() as c:
        h = env.bearer()
        for _ in range(3):
            assert (await c.post(VERIFY, json={}, headers=h)).status_code == 202
        assert env.sender.messages == []
        auth.update_user(auth_emulator.uid("u1"), email_verified=False, app=auth_emulator.app)
        r = await c.post(VERIFY, json={}, headers=h)
    assert r.status_code == 202 and len(env.sender.messages) == 1


@pytest.mark.parametrize("mode", ["worker", "voice"])
async def test_worker_and_voice_start_without_app_base_url(blobs, mode, auth_emulator, *, db_factory):
    settings = settings_from_env({"ENV": "staging", "SERVICE_MODE": mode, "UID_HMAC_KEY": "k",
                                  "ADAPTERS": "stub", "AUTH_PROJECT": auth_emulator.project,
                                  "WORKER_URL": "https://w.run.app", "TASKS_SA": "t@p.iam"})  # fmt: skip
    app = create_app(settings, db=db_factory(blobs), blobs=blobs)  # fmt: skip
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    ) as c:
        assert (await c.get("/v1/healthz")).status_code == 200


async def test_api_starts_without_app_base_url_verify_503_reset_logged(blobs, caplog, auth_emulator, *, db_factory):
    settings = settings_from_env({"ENV": "staging", "SERVICE_MODE": "api", "UID_HMAC_KEY": "k",
                                  "ADAPTERS": "stub", "AUTH_PROJECT": auth_emulator.project})  # fmt: skip
    sender = RecordingSender()
    app = create_app(settings, db=db_factory(blobs), blobs=blobs,
                     auth_links=auth_emulator.links, email_sender=sender)  # fmt: skip
    with caplog.at_level(logging.INFO):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
        ) as c:
            assert (await c.get("/v1/healthz")).status_code == 200
            r = await c.post(VERIFY, json={}, headers=signed_bearer(auth_emulator.token("u1")))
            assert r.status_code == 503
            assert r.json()["details"][0]["code"] == "email_unavailable"
            r = await c.post(RESET, json={"email": auth_emulator.email()})
            assert (r.status_code, r.text) == (202, "{}")
        app.state.queue.drain()
    assert sender.messages == []
    outs = [json.loads(render(x)).get("outcome") for x in caplog.records
            if x.name == "onolys_api.events" and '"email_kind": "reset"' in render(x)]  # fmt: skip
    assert "unconfigured" in outs
