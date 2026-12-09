"""Worker routes enforce OIDC and map Cloud Tasks attempts to runner results."""

import httpx
import pytest
from onolys_engine import ConfigError
from tasks import test_worker
from tasks.test_worker import SA, SID, UID, WORKER_URL

from onolys_api.app import create_app
from onolys_api.external.firebase_auth.verify import GoogleInvokerVerifier
from onolys_api.sessions import docs as sessions_docs
from onolys_api.tasks.errors import RetryableError
from onolys_api.tasks.handlers import HANDLER_SPECS
from onolys_api.utils.config import Settings
from onolys_api.utils.error_codes import ErrorCode

repo = test_worker.repo


def mint(**kwargs):
    return "valid-worker-token" if not kwargs else "invalid-worker-token"


def verifier():
    return GoogleInvokerVerifier(WORKER_URL, SA)


@pytest.fixture(autouse=True)
def google_verification(monkeypatch):
    def verify(token, request, **kwargs):
        if token != "valid-worker-token":
            raise ValueError("invalid token")
        return {"aud": WORKER_URL, "email": SA, "email_verified": True}
    monkeypatch.setattr("google.oauth2.id_token.verify_oauth2_token", verify)


@pytest.fixture
def worker_settings():
    return Settings(env="staging", service_mode="worker", adapters="stub",
                    tasks_queue="steps-staging", tasks_sa=SA, worker_url=WORKER_URL,
                    gcp_project="onolys", region="us-central1")  # fmt: skip


async def _post(app, kind="validate", body=None, headers=None):
    body = body or {"kind": kind, "uid": UID, "sid": SID, "request_id": "req-9"}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    ) as c:
        return await c.post(f"/tasks/{kind}", json=body, headers=headers or {})


@pytest.fixture
def worker_app(worker_settings, repo, blobs):
    app = create_app(worker_settings, db=repo, blobs=blobs, oidc_verifier=verifier())
    app.state.runner.handlers["validate"] = HANDLER_SPECS["validate"].bind(lambda ctx: None)
    return app


async def test_worker_rejects_missing_or_bad_oidc(worker_app):
    assert (await _post(worker_app)).status_code == 401
    bad = {"Authorization": f"Bearer {mint(aud='https://x.run.app')}"}
    assert (await _post(worker_app, headers=bad)).status_code == 401
    assert (await _post(worker_app, headers={"Authorization": "Bearer junk"})).status_code == 401
    assert repo_untouched(worker_app)


def repo_untouched(app):
    return "validate" not in sessions_docs.get_session(app.state.db, UID, SID).steps


async def test_worker_accepts_valid_oidc_and_maps_retry_header(worker_app):
    good = {"Authorization": f"Bearer {mint()}"}
    r = await _post(worker_app, headers=good)
    assert r.status_code == 200
    assert sessions_docs.get_session(worker_app.state.db, UID, SID).steps["validate"].status == "done"


async def test_worker_route_returns_503_then_200_on_retry_header(worker_settings, repo, blobs):
    app = create_app(worker_settings, db=repo, blobs=blobs, oidc_verifier=verifier())

    def fn(ctx):
        if ctx.attempt == 1:
            raise RetryableError(ErrorCode.UPSTREAM_UNAVAILABLE)

    app.state.runner.handlers["validate"] = HANDLER_SPECS["validate"].bind(fn)
    h = {"Authorization": f"Bearer {mint()}"}
    assert (await _post(app, headers=h)).status_code == 503
    assert (await _post(app, headers={**h, "X-CloudTasks-TaskRetryCount": "1"})).status_code == 200


async def test_worker_route_unknown_kind_404_and_hidden_from_schema(worker_app):
    h = {"Authorization": f"Bearer {mint()}"}
    assert (
        await _post(
            worker_app,
            kind="nope",
            body={"kind": "validate", "uid": UID, "sid": SID},
            headers=h,
        )
    ).status_code == 404
    assert not any(p.startswith("/tasks") for p in worker_app.openapi()["paths"])


@pytest.mark.parametrize("env", ["local", "test"])
async def test_oidc_bypassed_only_in_local_test(env, repo, blobs):
    s = Settings(env=env, service_mode="combined")
    app = create_app(s, db=repo, blobs=blobs)
    app.state.runner.handlers["validate"] = HANDLER_SPECS["validate"].bind(lambda ctx: None)
    assert (await _post(app)).status_code == 200


def test_worker_non_local_requires_worker_url_and_sa(worker_settings, repo, blobs):
    with pytest.raises(ConfigError):
        create_app(worker_settings.model_copy(update={'worker_url': ""}), db=repo, blobs=blobs)
