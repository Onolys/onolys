"""The complete stub flow over HTTP (fake repo/blobs/adapters, in-memory queue).

Both rating orders (before and after transcription finishes), report v1 then v2, and
`GET /sessions` listing a done, a failed and an in-flight session together.
"""

import uuid
from dataclasses import replace

import httpx
import pytest
from audio_helpers import MAGIC, StubTools
from cards import valid_card

from onolys_api.app import create_app

pytestmark = pytest.mark.integration
CARD = valid_card()
ROUTES = (
    "cheap: &s {litellm_id: anthropic/x, api_key_env: K}\nmid: *s\nstrong: *s\n"
    "presets:\n  default: {routes: {}}\n  fast: {routes: {}}\n"
)


class Flow:
    def __init__(self, app, client) -> None:
        self.app, self.c = app, client
        self.h = {"Authorization": f"Bearer test:u{uuid.uuid4().hex[:10]}"}

    def drain(self) -> None:
        self.app.state.queue.drain()

    async def get(self, path: str) -> dict:
        r = await self.c.get(f"/v1{path}", headers=self.h)
        assert r.status_code == 200, (path, r.text)
        return r.json()

    async def create(self, title: str | None = None) -> str:
        r = await self.c.post("/v1/sessions", json={"title": title}, headers=self.h)
        assert r.status_code == 202
        return r.json()["session"]["id"]

    async def upload(self, sid: str) -> None:
        up = (
            await self.c.post(
                f"/v1/sessions/{sid}/audio",
                json={"content_type": "audio/wav", "size_bytes": len(MAGIC["wav"])},
                headers=self.h,
            )
        ).json()
        put = await self.c.put(
            up["upload_url"].removeprefix("http://localhost:8000"),
            content=MAGIC["wav"],
            headers=up["required_headers"],
        )
        assert put.status_code == 200
        done = await self.c.post(f"/v1/sessions/{sid}/audio/complete", headers=self.h)
        assert done.status_code == 202

    async def confirm(self, sid: str) -> None:
        r = await self.c.post(
            f"/v1/sessions/{sid}/speakers/confirm", json={"clinician_speaker": "S1"}, headers=self.h
        )
        assert r.status_code == 202, r.text

    async def rate(self, sid: str) -> None:
        r = await self.c.put(
            f"/v1/sessions/{sid}/rating", json={"final": True, "card": CARD}, headers=self.h
        )
        assert r.status_code in (200, 202), r.text


@pytest.fixture
async def flow(settings, blobs, tmp_path, *, repo_factory):
    routes = tmp_path / "routes.yaml"
    routes.write_text(ROUTES)
    (tmp_path / "stt_providers.yaml").write_text(
        "providers:\n  base: {provider: p1, model: m1}\ndefault: base\nby_language: {}\n"
    )
    app = create_app(
        replace(settings, extra_presets=("fast",), routes_file=str(routes), adapters="stub"),
        repo=repo_factory(blobs),
        blobs=blobs,
        audio_tools=StubTools(),
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        yield Flow(app, c)


async def test_complete_flow_over_http_both_rating_orders(flow):
    # Order 1: the card is final BEFORE transcription finishes; speaker confirm starts the run.
    s1 = await flow.create("rating first")
    s = await flow.get(f"/sessions/{s1}")
    assert s["status"] == "created" and s["flags"]["rating_submitted"] is False
    await flow.rate(s1)
    await flow.upload(s1)
    assert (await flow.get(f"/sessions/{s1}"))["status"] == "validating"
    flow.drain()
    s = await flow.get(f"/sessions/{s1}")
    assert s["status"] == "awaiting_input"
    assert s["flags"] == {"transcript_ready": True, "speaker_confirmed": False,
                          "rating_submitted": True, "has_rating": True}  # fmt: skip
    await flow.confirm(s1)
    assert (await flow.get(f"/sessions/{s1}"))["status"] == "running"
    flow.drain()
    s = await flow.get(f"/sessions/{s1}")
    assert (s["status"], s["progress"], s["latest_report_version"]) == ("report_ready", 100, 1)

    # Order 2: the card is final AFTER transcription; the final PUT starts the run.
    s2 = await flow.create("rating last")
    await flow.upload(s2)
    flow.drain()
    await flow.confirm(s2)
    assert (await flow.get(f"/sessions/{s2}"))["status"] == "awaiting_input"
    await flow.rate(s2)
    assert (await flow.get(f"/sessions/{s2}"))["status"] == "running"
    flow.drain()
    assert (await flow.get(f"/sessions/{s2}"))["status"] == "report_ready"

    # a ready report makes the rating final: no re-run, no new final rating.
    r = await flow.c.post(f"/v1/sessions/{s1}/runs", json={}, headers=flow.h)
    assert (r.status_code, r.json()["details"][0]["code"]) == (409, "rating_final")
    r = await flow.c.put(
        f"/v1/sessions/{s1}/rating", json={"final": True, "card": CARD}, headers=flow.h
    )
    assert (r.status_code, r.json()["details"][0]["code"]) == (409, "rating_final")
    assert (await flow.get(f"/sessions/{s1}"))["latest_report_version"] == 1
    assert (await flow.c.get(f"/v1/sessions/{s1}/reports/2", headers=flow.h)).status_code == 404
    listed = {i["id"]: i for i in (await flow.get("/sessions"))["items"]}
    assert listed[s1]["latest_report_version"] == listed[s2]["latest_report_version"] == 1


async def test_list_shows_done_failed_and_inflight(flow):
    done = await flow.create("done")
    await flow.upload(done)
    flow.drain()
    await flow.confirm(done)
    await flow.rate(done)
    flow.drain()

    failed = await flow.create("bad [fail:no_speech]")  # FixtureStt magic title
    await flow.upload(failed)
    flow.drain()

    inflight = await flow.create("inflight")
    await flow.upload(inflight)  # validate task queued, not delivered

    items = (await flow.get("/sessions"))["items"]
    by_id = {i["id"]: i for i in items}
    assert set(by_id) == {done, failed, inflight}
    assert (by_id[done]["status"], by_id[done]["latest_report_version"]) == ("report_ready", 1)
    assert (by_id[failed]["status"], by_id[failed]["error_code"]) == ("failed", "no_speech")
    assert by_id[inflight]["status"] == "validating"
    assert by_id[inflight]["error_code"] is None


async def test_combined_staging_auto_runs_stub_flow_to_report(blobs, tmp_path, monkeypatch, *, repo_factory):
    """PR preview config: ENV=staging, combined, stub adapters, no WORKER_URL/TASKS_SA. Nothing calls
    drain(): the auto queue must carry a session to report_ready."""
    import asyncio

    from onolys_engine import Engine

    from onolys_api.config import Settings
    from onolys_api.jobs import transcribe

    engine_runs = []
    original_run = Engine.run

    async def run_engine(self, request, options=None):
        engine_runs.append((request, options))
        return await original_run(self, request, options)

    monkeypatch.setattr(Engine, "run", run_engine)
    monkeypatch.setattr(transcribe, "POLL_INTERVAL_S", 0.05)  # the real delayed poll is 15 s

    routes = tmp_path / "routes.yaml"
    routes.write_text(ROUTES)
    (tmp_path / "stt_providers.yaml").write_text(
        "providers:\n  base: {provider: p1, model: m1}\ndefault: base\nby_language: {}\n"
    )

    class Verifier:
        def verify(self, token: str) -> str:
            return token.removeprefix("test:")

    s = Settings(env="staging", service_mode="combined", auth_mode="idp", adapters="stub",
                 auth_project="onolys", gcp_project="onolys", routes_file=str(routes), extra_presets=("fast",))  # fmt: skip
    app = create_app(s, repo=repo_factory(blobs), blobs=blobs, audio_tools=StubTools(),
                     token_verifier=Verifier())  # fmt: skip
    from onolys_api.adapters.real import RealEvaluation
    assert isinstance(app.state.adapters.evaluation, RealEvaluation)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        f = Flow(app, c)

        async def until(sid, status):
            for _ in range(200):
                if (await f.get(f"/sessions/{sid}"))["status"] == status:
                    return
                await asyncio.sleep(0.05)
            raise AssertionError((await f.get(f"/sessions/{sid}"))["status"])

        sid = await f.create("preview")
        await f.upload(sid)
        await until(sid, "awaiting_input")
        await f.rate(sid)
        await f.confirm(sid)
        await until(sid, "report_ready")

    assert len(engine_runs) == 1
    request, options = engine_runs[0]
    from onolys_engine import FixtureClient

    assert isinstance(options.llm, FixtureClient)
    assert {r.response_model.__name__ for r in options.llm.received} == {
        "CodeResponse", "GlobalsResponse", "TipsResponse"
    }
    assert len(request.transcript.turns) >= 8
