"""Staged audio uploads, queued payloads and worker log assertions."""


import json

import httpx

from helpers.audio import StubTools, alice_headers
from helpers.logging import render
from onolys_api.app import create_app
from onolys_api.audio.ffmpeg import ProbeResult
from onolys_api.external.cloud_tasks.queue import TaskPayload
from onolys_api.sessions import docs as sessions_docs


class RecordingQueue:
    def __init__(self):
        self.payloads: list[TaskPayload] = []

    def enqueue(self, payload, delay_s=0.0):
        self.payloads.append(payload)


async def submit_goal(client, sid, headers, goal="Walk more"):
    result = await client.put(
        f"/v1/sessions/{sid}/rating",
        json={"final": True, "no_rating": True, "card": {"change_goal": goal}},
        headers=headers,
    )
    assert result.status_code == 202, result.text


def drain_until_task(queue, kind):
    for _ in range(100):
        assert queue.pending, f"No pending {kind} delivery"
        if queue.pending[0].kind == kind:
            return
        queue.deliver(queue.pending.pop(0))
    raise AssertionError(f"No {kind} delivery after 100 tasks")


async def _staged_session(settings, repo, blobs, data):
    app = create_app(
        settings,
        db=repo,
        blobs=blobs,
        audio_tools=StubTools(
            probe=ProbeResult(duration_s=900.0, audio_streams=1, video_streams=0)
        ),
    )
    c = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    )
    sid = (await c.post("/v1/sessions", json={}, headers=alice_headers())).json()["session"]["id"]
    up = (
        await c.post(
            f"/v1/sessions/{sid}/audio",
            json={"content_type": "audio/wav", "size_bytes": len(data)},
            headers=alice_headers(),
        )
    ).json()
    blobs.put_bytes(f"uploads/alice/{sid}/{up['upload_id']}", data)
    await submit_goal(c, sid, alice_headers())
    return app, c, sid, up["upload_id"]


def _lines(caplog):
    return [json.loads(render(r)) for r in caplog.records if r.name.startswith("onolys_api")]


def _make_session(repo):
    from onolys_api.sessions.models import SessionDoc, SessionStatusDoc

    sid = "a" * 32
    sessions_docs.create_session(repo,
        "alice",
        sid,
        SessionDoc(uid="alice", state="validating"),
        SessionStatusDoc(uid="alice", state="validating"),
    )
    return sid
