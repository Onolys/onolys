"""`/v1/auth/email/*` routes."""

import json
import logging
import uuid
from unittest.mock import Mock

import httpx
import pytest
from firebase_admin import auth
from helpers.settings import settings_from_env
from log_helpers import render
from test_auth import KID, PROJECT, PUB, mint
from test_auth import bearer as signed_bearer

from onolys_api.adapters.base import AdapterError
from onolys_api.app import create_app
from onolys_api.auth.idtoken import IdTokenVerifier
from onolys_api.config import Settings
from onolys_api.email.rate import FirestoreRateStore
from onolys_api.email.sender import RecordingSender

pytestmark = pytest.mark.integration

BASE = "https://onolys-staging-app.web.app"
EMAIL = "phi.person@example.org"
VERIFY = "/v1/auth/email/verification"
RESET = "/v1/auth/email/password-reset"



def bearer(uid="u1"):
    return {"Authorization": f"Bearer test:{uid}"}


class Env:
    def __init__(self, blobs, auth_emulator, sender=None, links=None, *, repo_factory):
        self.sender = sender or RecordingSender()
        self.links = links or auth_emulator.links
        settings = Settings(
            env="test", service_mode="api", auth_mode="fake", auth_project=auth_emulator.project,
            app_base_url=BASE, uid_hmac_key="k", adapters="stub",
        )  # fmt: skip
        repo = repo_factory(blobs)
        self.app = create_app(
            settings,
            repo=repo,
            blobs=blobs,
            email_sender=self.sender,
            auth_links=self.links,
            email_rate_store=FirestoreRateStore(
                repo._client, collection=f"email_rate_{uuid.uuid4().hex}"
            ),
        )

    def client(self):
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app, raise_app_exceptions=False),
            base_url="http://t",
        )


@pytest.fixture
def env(blobs, auth_emulator, *, repo_factory):
    return Env(blobs, auth_emulator, repo_factory=repo_factory)


async def test_verify_sends_to_account_address_with_configured_host(env):
    async with env.client() as c:
        r = await c.post(
            VERIFY,
            json={"next": "/sessions"},
            headers={**bearer(), "Host": "evil.test",
                     "Origin": "https://evil.test", "X-Forwarded-Host": "evil.test"},
        )  # fmt: skip
    assert r.status_code == 202 and r.json() == {}
    [m] = env.sender.messages
    assert m["to"] == EMAIL
    assert f"{BASE}/auth/action?mode=verifyEmail&oobCode=" in m["text"]
    assert "evil.test" not in m["text"] + m["html"]


async def test_reset_sends_reset_mode(env):
    async with env.client() as c:
        r = await c.post(RESET, json={"email": EMAIL})
    assert r.status_code == 202 and r.json() == {}
    [m] = env.sender.messages
    assert m["to"] == EMAIL and f"{BASE}/auth/action?mode=resetPassword" in m["text"]


async def test_reset_identical_for_known_unknown_disabled_limited_and_errors(blobs, auth_emulator, *, repo_factory):
    env = Env(blobs, auth_emulator, repo_factory=repo_factory)
    async with env.client() as c:
        known = await c.post(RESET, json={"email": EMAIL})
        limited = await c.post(RESET, json={"email": EMAIL})
        unknown = await c.post(RESET, json={"email": "nobody@example.org"})
        disabled = await c.post(RESET, json={"email": "off@example.org"})
    outs = [known, limited, unknown, disabled]
    assert {(r.status_code, r.text) for r in outs} == {(202, "{}")}
    assert [m["to"] for m in env.sender.messages] == [EMAIL]  # unknown/disabled/limited: nothing

    links = auth_emulator.links
    links.password_reset = Mock(side_effect=AdapterError("auth_links_failed"))
    env2 = Env(blobs, auth_emulator, links=links, repo_factory=repo_factory)
    async with env2.client() as c:
        r = await c.post(RESET, json={"email": EMAIL})
    assert (r.status_code, r.text) == (202, "{}") and env2.sender.messages == []


async def test_reset_send_failure_after_202_is_only_logged(blobs, caplog, auth_emulator, *, repo_factory):
    class Down(RecordingSender):
        def send(self, *a, **k):
            e = AdapterError("email_send_failed")
            e.provider_status = 500
            raise e

    env = Env(blobs, auth_emulator, sender=Down(), repo_factory=repo_factory)
    with caplog.at_level(logging.INFO):
        async with env.client() as c:
            r = await c.post(RESET, json={"email": EMAIL})
    assert (r.status_code, r.text) == (202, "{}")
    lines = [json.loads(render(x)) for x in caplog.records if x.name == "onolys_api.events"]
    ev = [d for d in lines if d["message"] == "auth_email"]
    assert ev[0]["outcome"] == "send_failed" and ev[0]["provider_status"] == 500


async def test_verify_auth_matrix_and_already_verified(env):
    async with env.client() as c:
        assert (await c.post(VERIFY, json={})).status_code == 401
        r = await c.post(VERIFY, json={}, headers={"X-API-Key": "onolys_x_y"})
        assert r.status_code == 403
        r = await c.post(VERIFY, json={}, headers=bearer("u2"))
        assert (r.status_code, r.json()) == (202, {})
        assert env.sender.messages == []
        r = await c.post(VERIFY, json={}, headers=bearer())
        assert r.status_code == 202
    assert len(env.sender.messages) == 1


async def test_verify_second_within_minute_429_and_send_failure_503(blobs, auth_emulator, *, repo_factory):
    env = Env(blobs, auth_emulator, repo_factory=repo_factory)
    async with env.client() as c:
        h = bearer()
        assert (await c.post(VERIFY, json={}, headers=h)).status_code == 202
        r = await c.post(VERIFY, json={}, headers=h)
    assert r.status_code == 429 and r.json()["details"][0]["code"] == "rate_limited"
    assert len(env.sender.messages) == 1

    class Down(RecordingSender):
        def send(self, *a):
            raise AdapterError("email_send_failed")

    env2 = Env(blobs, auth_emulator, sender=Down(), repo_factory=repo_factory)
    async with env2.client() as c:
        r = await c.post(VERIFY, json={}, headers=bearer())
    assert r.status_code == 503
    assert r.json()["details"] == [
        {"code": "email_unavailable", "message": "Email is temporarily unavailable."}
    ]


async def test_logs_never_contain_email_link_or_code(blobs, caplog, auth_emulator, *, repo_factory):
    env = Env(blobs, auth_emulator, repo_factory=repo_factory)
    with caplog.at_level(logging.DEBUG):
        async with env.client() as c:
            await c.post(VERIFY, json={}, headers=bearer())
            await c.post(VERIFY, json={}, headers=bearer())  # 429
            await c.post(RESET, json={"email": EMAIL})
            await c.post(RESET, json={"email": "nobody@example.org"})
    ours = "\n".join(
        render(r) for r in caplog.records if r.name.split(".")[0] not in {"httpx", "httpcore"}
    )
    assert "auth_email" in ours
    for secret in (EMAIL, "nobody@example.org", "oobCode",
                   "/auth/action", BASE):  # fmt: skip
        assert secret not in ours
    assert all(code["oobCode"] not in ours for code in auth_emulator.oob_codes())
    reset_lines = [
        json.loads(render(x)) for x in caplog.records
        if x.name == "onolys_api.events" and '"email_kind": "reset"' in render(x)
    ]  # fmt: skip
    assert reset_lines and all("uid_hash" not in d for d in reset_lines)


async def test_app_serves_without_resend_key_and_verify_503(blobs, auth_emulator, *, repo_factory):
    settings = Settings(
        env="staging", service_mode="api", auth_mode="idp", auth_project=PROJECT,
        app_base_url=BASE, uid_hmac_key="k", adapters="real", resend_api_key="",
    )  # fmt: skip
    app = create_app(
        settings,
        repo=repo_factory(blobs),
        blobs=blobs,
        token_verifier=IdTokenVerifier(PROJECT, fetch_certs=lambda: {KID: PUB}),
        auth_links=auth_emulator.links,
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    ) as c:
        assert (await c.get("/v1/healthz")).status_code == 200
        r = await c.post(VERIFY, json={}, headers=signed_bearer(mint(verified=False)))
        assert r.status_code == 503
        assert r.json()["details"][0]["code"] == "email_unavailable"
        r = await c.post(RESET, json={"email": EMAIL})
        assert (r.status_code, r.text) == (202, "{}")


async def test_already_verified_consumes_no_rate_slot(env, auth_emulator):
    auth.update_user("u1", email_verified=True, app=auth_emulator.app)
    async with env.client() as c:
        h = bearer()
        for _ in range(3):
            assert (await c.post(VERIFY, json={}, headers=h)).status_code == 202
        assert env.sender.messages == []
        auth.update_user("u1", email_verified=False, app=auth_emulator.app)
        r = await c.post(VERIFY, json={}, headers=h)
    assert r.status_code == 202 and len(env.sender.messages) == 1  # not 429


async def test_reset_ip_bucket_ignores_spoofed_forwarded_prefix(blobs, auth_emulator, *, repo_factory):
    env = Env(blobs, auth_emulator, repo_factory=repo_factory)
    async with env.client() as c:
        for i in range(20):
            xff = f"10.0.0.{i}, 203.0.113.9, 130.211.0.1"
            assert (await c.post(RESET, json={"email": f"x{i}@example.org"},
                                 headers={"X-Forwarded-For": xff})).status_code == 202  # fmt: skip
        r = await c.post(RESET, json={"email": EMAIL},
                         headers={"X-Forwarded-For": "10.9.9.9, 203.0.113.9, 130.211.0.1"})  # fmt: skip
    assert r.status_code == 202 and env.sender.messages == []  # 21st from the same real IP


@pytest.mark.parametrize("mode", ["worker", "voice"])
async def test_worker_and_voice_start_without_app_base_url(blobs, mode, auth_emulator, *, repo_factory):
    settings = settings_from_env({"ENV": "staging", "SERVICE_MODE": mode, "UID_HMAC_KEY": "k",
                                  "ADAPTERS": "stub", "AUTH_MODE": "idp", "AUTH_PROJECT": PROJECT,
                                  "WORKER_URL": "https://w.run.app", "TASKS_SA": "t@p.iam"})  # fmt: skip
    app = create_app(settings, repo=repo_factory(blobs), blobs=blobs,
                     token_verifier=IdTokenVerifier(PROJECT, fetch_certs=lambda: {KID: PUB}))  # fmt: skip
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    ) as c:
        assert (await c.get("/v1/healthz")).status_code == 200


async def test_api_starts_without_app_base_url_verify_503_reset_logged(blobs, caplog, auth_emulator, *, repo_factory):
    settings = settings_from_env({"ENV": "staging", "SERVICE_MODE": "api", "UID_HMAC_KEY": "k",
                                  "ADAPTERS": "stub", "AUTH_MODE": "idp", "AUTH_PROJECT": PROJECT})  # fmt: skip
    sender = RecordingSender()
    app = create_app(settings, repo=repo_factory(blobs), blobs=blobs,
                     token_verifier=IdTokenVerifier(PROJECT, fetch_certs=lambda: {KID: PUB}),
                     auth_links=auth_emulator.links, email_sender=sender)  # fmt: skip
    with caplog.at_level(logging.INFO):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
        ) as c:
            assert (await c.get("/v1/healthz")).status_code == 200
            r = await c.post(VERIFY, json={}, headers=signed_bearer(mint(verified=False)))
            assert r.status_code == 503
            assert r.json()["details"][0]["code"] == "email_unavailable"
            r = await c.post(RESET, json={"email": EMAIL})
            assert (r.status_code, r.text) == (202, "{}")
    assert sender.messages == []
    outs = [json.loads(render(x)).get("outcome") for x in caplog.records
            if x.name == "onolys_api.events" and '"email_kind": "reset"' in render(x)]  # fmt: skip
    assert "unconfigured" in outs
