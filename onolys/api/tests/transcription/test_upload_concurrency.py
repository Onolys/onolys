"""Upload concurrency."""

import asyncio
import json
import threading
from types import SimpleNamespace

import httpx
import pytest
from helpers.audio import alice_headers

from onolys_api.app import create_app
from onolys_api.sessions import docs as sessions_docs

pytestmark = pytest.mark.unit


async def test_transcript_upload_does_not_block_the_event_loop(settings, blobs, monkeypatch, *, db_factory):
    repo = db_factory(blobs)
    gate = SimpleNamespace(
        armed=False, entered=threading.Event(), release=threading.Event(), timed_out=False
    )
    get_session = sessions_docs.get_session

    def gated_get_session(db, uid, sid):
        if db is repo and gate.armed:
            gate.armed = False
            gate.entered.set()
            if not gate.release.wait(1.0):
                gate.timed_out = True
        return get_session(db, uid, sid)

    monkeypatch.setattr(sessions_docs, "get_session", gated_get_session)
    app = create_app(settings, db=repo, blobs=blobs)
    words = " ".join(["word"] * 30)
    body = json.dumps(
        {
            "turns": [
                {"id": "t1", "speaker": "T", "text": words, "role": "clinician"},
                {"id": "t2", "speaker": "C", "text": words, "role": "client"},
            ]
        }
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    ) as c:
        sid = (await c.post("/v1/sessions", json={}, headers=alice_headers())).json()["session"]["id"]
        gate.armed = True
        put = asyncio.create_task(
            c.put(
                f"/v1/sessions/{sid}/transcript",
                content=body,
                headers={**alice_headers(), "Content-Type": "application/json"},
            )
        )
        await asyncio.to_thread(gate.entered.wait, 2.0)
        try:
            health = await asyncio.wait_for(c.get("/v1/healthz"), 3.0)
        finally:
            gate.release.set()
        r = await put
    assert health.status_code == 200
    assert not gate.timed_out, "the handler blocked the event loop on the sync repo call"
    assert r.status_code == 202, r.text
