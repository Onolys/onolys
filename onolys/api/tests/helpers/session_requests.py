"""Authenticated session requests shared by feature behavior tests."""

from datetime import UTC, datetime

import httpx
import pytest

from helpers.auth import emulator_token
from onolys_api.app import create_app
from onolys_api.voice import docs as interview_docs
from onolys_api.voice.docs import InterviewDoc

UID = "alice"


def alice_headers():
    return {"Authorization": "Bearer " + emulator_token(UID)}


SCENARIO = "sample-drinking-ambivalent"


WORDS = " ".join(["word"] * 30)


TXT = f"Therapist: {WORDS}\nClient: {WORDS}"


T0 = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


@pytest.fixture
def repo(blobs, *, db_factory):
    return db_factory(blobs)


@pytest.fixture
async def api(settings, repo, blobs):
    app = create_app(settings, db=repo, blobs=blobs)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    ) as c:
        c.app = app  # type: ignore[attr-defined]
        yield c


def interview(repo, iid="a1b2c3d4" + "0" * 24, state="ended", **kw):
    interview_docs.create_interview(repo,
        UID, iid,
        InterviewDoc(uid=UID, scenario_id=SCENARIO, voice="Kore", state=state,
                     reservation_date="2026-11-21", **kw),
    )  # fmt: skip
    return iid


async def put_txt(api, sid, body=TXT):
    return await api.put(
        f"/v1/sessions/{sid}/transcript", content=body,
        headers={**alice_headers(), "Content-Type": "text/plain"},
    )


async def new_session(api, **body):
    r = await api.post("/v1/sessions", headers=alice_headers(), json=body)
    assert r.status_code == 202, r.text
    return r.json()["session"]["id"]
