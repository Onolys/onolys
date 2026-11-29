from typing import Annotated

import httpx
import pytest
from fastapi import Depends
from helpers.auth import bearer

from onolys_api.app import create_app
from onolys_api.auth import deps
from onolys_api.config import Settings

pytestmark = pytest.mark.unit


async def test_unverified_dependency_is_token_only_and_existing_guard_unchanged(blobs, auth_emulator, *, repo_factory):
    app = create_app(
        Settings(env="staging", service_mode="api", auth_project=auth_emulator.project),
        repo=repo_factory(blobs),
        blobs=blobs,
    )

    @app.get("/unverified-probe")
    def probe(user: Annotated[deps.AuthUser, Depends(deps.current_user_unverified_ok)]):
        return {"uid": user.uid}

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        token = auth_emulator.token("u1")
        assert (await client.get("/unverified-probe", headers=bearer(token))).json() == {
            "uid": auth_emulator.uid()
        }
        old = await client.get("/v1/api-key", headers=bearer(token))
        assert old.status_code == 403
        assert old.json()["details"][0]["code"] == "email_unverified"
        assert (await client.get("/unverified-probe")).status_code == 401
        assert (
            await client.get("/unverified-probe", headers={"X-API-Key": "any"})
        ).status_code == 403
        assert (
            await client.get("/unverified-probe", headers=bearer("bad-audience-token"))
        ).status_code == 401
        assert (
            await client.get(
                "/unverified-probe", headers=bearer("invalid-signature-token")
            )
        ).status_code == 401
