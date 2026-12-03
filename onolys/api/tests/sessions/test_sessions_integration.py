"""Dashboard listing over a real repo: in-flight, failed and done sessions.

Runs against the isolated local Firestore emulator.
"""

import uuid

import httpx
import pytest
from helpers.auth import emulator_token

from onolys_api.app import create_app
from onolys_api.external.gcs.local import LocalBlobStore
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions import state as m
from onolys_api.sessions.models import SessionError
from onolys_api.utils.config import Settings

pytestmark = pytest.mark.integration


@pytest.fixture
def repo(tmp_path, *, db_factory):
    blobs = LocalBlobStore(tmp_path / "blobs", bucket="test-bucket")
    return db_factory(blobs)


async def test_list_shows_inflight_failed_and_done(repo, tmp_path):
    uid = f"u{uuid.uuid4().hex[:10]}"
    h = {"Authorization": "Bearer " + emulator_token(uid)}
    app = create_app(Settings(env="test"), db=repo, blobs=repo.blobs)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        ids = {}
        for name in ("inflight", "failed", "done"):
            r = await c.post("/v1/sessions", json={"title": name}, headers=h)
            assert r.status_code == 202
            ids[name] = r.json()["session"]["id"]
        for name in ("inflight", "failed", "done"):
            for to in ("uploading", "validating", "transcribing"):
                m.advance(repo, uid, ids[name], to=to)
        m.advance(
            repo,
            uid,
            ids["failed"],
            to="failed",
            error=SessionError(code="no_speech", step="transcribe"),
        )
        for to in ("awaiting_input", "running"):
            m.advance(repo, uid, ids["done"], to=to)
        m.advance(repo, uid, ids["done"], to="report_ready", latest_report_version=2)

        # status docs agree with what the list says
        assert sessions_docs.get_status(repo, uid, ids["done"]).progress == 100
        assert sessions_docs.get_status(repo, uid, ids["failed"]).error_code == "no_speech"

        items = (await c.get("/v1/sessions", headers=h)).json()["items"]
        by_id = {i["id"]: i for i in items}
        assert [i["id"] for i in items] == [ids["done"], ids["failed"], ids["inflight"]]
        assert by_id[ids["inflight"]]["status"] == "transcribing"
        assert (by_id[ids["failed"]]["status"], by_id[ids["failed"]]["error_code"]) == (
            "failed",
            "no_speech",
        )
        assert (by_id[ids["done"]]["status"], by_id[ids["done"]]["latest_report_version"]) == (
            "report_ready",
            2,
        )

        p1 = (await c.get("/v1/sessions?limit=2", headers=h)).json()
        p2 = (await c.get(f"/v1/sessions?limit=2&cursor={p1['next_cursor']}", headers=h)).json()
        assert len(p1["items"]) == 2 and len(p2["items"]) == 1 and p2["next_cursor"] is None

        other = {"Authorization": "Bearer " + emulator_token('someone-else')}
        assert (await c.get("/v1/sessions", headers=other)).json()["items"] == []
