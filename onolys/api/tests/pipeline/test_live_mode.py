"""Local real mode, no GCP. Real LLM, fixture STT.

`ADAPTERS=real`, `SERVICE_MODE=combined`, a local `stt_providers.yaml` whose default is
`provider: fixture`, the shipped Gemini routes. Real coding and tips run on the synthetic
evaluation fixture transcript (no rating); only STT is the fixture provider. The
repo and blob store are the in-memory fakes. Needs GEMINI_API_KEY.

Manual / nightly only (excluded by `-m "not live"`, the api pytest default):

    set -a; . ~/.config/onolys/keys.env; set +a
    uv run --package onolys-api pytest api/tests/pipeline/test_live_mode.py -m live -s
"""

import json
import os
import time
import uuid

import httpx
import pytest
from helpers.audio import MAGIC, StubTools
from helpers.auth import emulator_token
from helpers.engine_data import REPORT_SCHEMA
from helpers.engine_fixtures import TRANSCRIPT
from helpers.transcription import words
from jsonschema import Draft202012Validator

from onolys_api.app import create_app
from onolys_api.external.stt.providers import FixtureStt, uri_hash
from onolys_api.factory import build_adapters
from onolys_api.sessions import docs as sessions_docs
from onolys_api.utils.constants import TRANSCRIPT_ID

pytestmark = [pytest.mark.live, pytest.mark.integration]
REPORT = Draft202012Validator(json.loads(REPORT_SCHEMA.read_text()))

CARD = {"change_goal": "Walk more"}  # the run is gated on a submitted card; no rating content


class AnyUriFixtureStt(FixtureStt):
    """The `fixture` provider for any audio uri (the api stores a different uri per session)."""

    def __init__(self) -> None:
        super().__init__({})

    async def _submit(self, audio, params):
        self._fixtures[uri_hash(audio.uri)] = words({"A": 60, "B": 60})
        return await super()._submit(audio, params)


def _usages(node):
    """Every `usage` object in the report (`run_info.usage` of each engine)."""
    if isinstance(node, dict):
        if isinstance(node.get("usage"), dict) and "calls" in node["usage"]:
            yield node["usage"]
        for v in node.values():
            yield from _usages(v)
    elif isinstance(node, list):
        for v in node:
            yield from _usages(v)


async def test_real_mode_fixture_stt_real_llm_reaches_report_ready(settings, blobs, tmp_path, *, db_factory):
    if not os.environ.get("GEMINI_API_KEY"):
        pytest.skip("set GEMINI_API_KEY (live LLM)")
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    (cfg / "env").mkdir()
    (cfg / "env" / "routes.yaml").write_text("presets:\n  default: {routes: {}}\n")
    (cfg / "stt_providers.yaml").write_text(
        "providers:\n  fixture: {provider: fixture, model: fixture, max_audio_s: 1200}\ndefault: fixture\n"
        "by_language: {}\n"
    )
    s = settings.model_copy(update={'adapters': "real", 'service_mode': "combined", 'routes_file': str(cfg / "env" / "routes.yaml")})
    stt = AnyUriFixtureStt()
    adapters = build_adapters(s, stt_registry={"fixture": lambda: stt})
    repo = db_factory(blobs)
    app = create_app(s, db=repo, blobs=blobs, audio_tools=StubTools(), adapters=adapters)
    uid = f"u{uuid.uuid4().hex[:10]}"
    h = {"Authorization": "Bearer " + emulator_token(uid)}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        sid = (await c.post("/v1/sessions", json={"title": None}, headers=h)).json()["session"][
            "id"
        ]
        up = (
            await c.post(
                f"/v1/sessions/{sid}/audio",
                json={"content_type": "audio/wav", "size_bytes": len(MAGIC["wav"])},
                headers=h,
            )
        ).json()
        await c.put(
            up["upload_url"].removeprefix("http://localhost:8000"),
            content=MAGIC["wav"],
            headers=up["required_headers"],
        )
        await c.post(f"/v1/sessions/{sid}/audio/complete", headers=h)
        app.state.queue.drain()
        got = (await c.get(f"/v1/sessions/{sid}", headers=h)).json()
        assert got["status"] == "awaiting_input"
        # provider comes from the local stt_providers.yaml default
        assert sessions_docs.get_session(repo, uid, sid).stt.provider == "fixture"

        await c.post(
            f"/v1/sessions/{sid}/speakers/confirm", json={"clinician_speaker": "S1"}, headers=h
        )
        r = await c.put(
            f"/v1/sessions/{sid}/rating",
            json={"final": True, "no_rating": True, "card": CARD},
            headers=h,
        )
        assert r.status_code in (200, 202), r.text
        # the synthetic evaluation fixture transcript (with its speaker) replaces the STT one
        sessions_docs.put_transcript(repo, uid, sid, TRANSCRIPT_ID, TRANSCRIPT)
        sessions_docs.update_session(repo, uid, sid, {"clinician_speaker": "A"})
        t0 = time.monotonic()
        app.state.queue.drain()
        duration = time.monotonic() - t0
        got = (await c.get(f"/v1/sessions/{sid}", headers=h)).json()
        assert (got["status"], got["progress"]) == ("report_ready", 100), got
        report = (await c.get(f"/v1/sessions/{sid}/reports/1", headers=h)).json()["report"]
    REPORT.validate(report)
    calls = [u["calls"] for u in _usages(report)]
    print(f"LIVE_OK duration_s={duration:.1f} llm_calls={sum(calls)} usages={len(calls)}")
    assert sum(calls) > 0  # the LLM really ran
    assert stt.submits == 1
