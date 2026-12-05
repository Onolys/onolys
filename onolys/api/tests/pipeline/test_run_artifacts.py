"""A run through the REAL `Evaluation` adapter over fixtures leaves its
evidence where the run flow says: run artifacts (`code.json`, `tips.json`) in the blob store, `run_info`
on the run doc, `stt` / `preset` / `code_version` in the report header. The run has no rating
input: a submitted card and none leave the same artifacts.

No network: the engine's coding stage and tips generator return canned fixtures; everything else
(`run_miti`, report assembly, schema validation, the run task) is real. Data access uses the isolated local Firestore emulator.
"""

import uuid

import httpx
import pytest
from helpers.audio import StubTools
from helpers.auth import emulator_token
from helpers.engine_fixtures import TRANSCRIPT, patch_engine

from onolys_api.app import create_app
from onolys_api.external.stt.providers import FixtureStt
from onolys_api.factory import Adapters
from onolys_api.pipeline.engine import RealEvaluation
from onolys_api.runs import docs as run_docs
from onolys_api.sessions import docs as sessions_docs
from onolys_api.utils import paths
from onolys_api.utils.constants import TRANSCRIPT_ID
from pipeline.test_run import CARD, ROUTES, artifact_prefix

pytestmark = pytest.mark.integration
FILES = ("code", "tips")


@pytest.fixture(autouse=True)
def fixture_engine(monkeypatch):
    patch_engine(monkeypatch)


class Env:
    def __init__(self, app, client, repo, blobs):
        self.app, self.c, self.db, self.blobs = app, client, repo, blobs
        self.uid = f"u{uuid.uuid4().hex[:10]}"
        self.h = {"Authorization": "Bearer " + emulator_token(self.uid)}

    async def run(self, rating):
        from helpers.audio import MAGIC

        r = await self.c.post("/v1/sessions", json={"title": None}, headers=self.h)
        sid = r.json()["session"]["id"]
        up = (
            await self.c.post(
                f"/v1/sessions/{sid}/audio",
                json={"content_type": "audio/wav", "size_bytes": len(MAGIC["wav"])},
                headers=self.h,
            )
        ).json()
        await self.c.put(
            up["upload_url"].removeprefix("http://localhost:8000"),
            content=MAGIC["wav"],
            headers=up["required_headers"],
        )
        await self.c.post(f"/v1/sessions/{sid}/audio/complete", headers=self.h)
        self.app.state.queue.drain()
        # Install the fixture before acceptance freezes transcript and speaker inputs.
        sessions_docs.put_transcript(self.db, self.uid, sid, TRANSCRIPT_ID, TRANSCRIPT)
        await self.c.post(
            f"/v1/sessions/{sid}/speakers/confirm", json={"clinician_speaker": "A"}, headers=self.h
        )
        if rating is not None:
            r = await self.c.put(
                f"/v1/sessions/{sid}/rating", json={"final": True, "card": rating}, headers=self.h
            )
            assert r.status_code in (200, 202), r.text
        else:  # awaiting input: start the run without a rating (the session still has a goal)
            sessions_docs.update_session(self.db, self.uid, sid, {"change_goal": "Reduce evening drinking"})
            r = await self.c.put(
                f"/v1/sessions/{sid}/rating",
                json={"final": True, "no_rating": True, "card": {"change_goal": "Reduce evening drinking"}},
                headers=self.h,
            )
            assert r.status_code in (200, 202), r.text
        self.app.state.queue.drain()
        return sid


@pytest.fixture
async def env(settings, blobs, tmp_path, *, db_factory):
    (tmp_path / "env").mkdir(exist_ok=True)
    routes = tmp_path / "env" / "routes.yaml"
    routes.write_text(ROUTES)
    (tmp_path / "stt_providers.yaml").write_text(
        "providers:\n  base: {provider: p1, model: m1, max_audio_s: 1200}\ndefault: base\nby_language: {}\n"
    )
    repo = db_factory(blobs)
    real = RealEvaluation()  # real LiteLLM client from the preset (no call is made: seams)
    app = create_app(
        settings.model_copy(update={'routes_file': str(routes)}),
        db=repo,
        blobs=blobs,
        audio_tools=StubTools(),
        adapters=Adapters(stt=FixtureStt(), evaluation=real),
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        yield Env(app, c, repo, blobs)


async def test_submitted_card_run_leaves_artifacts_run_info_and_header(env):
    sid = await env.run(CARD)
    assert sessions_docs.get_session(env.db, env.uid, sid).state == "report_ready"
    (run,) = run_docs.list_runs(env.db, env.uid, sid)
    assert run.status == "done"
    prefix = artifact_prefix(env, run)
    assert prefix.startswith(f"{paths.run_prefix(env.uid, sid, run.run_id)}attempts/1-")
    assert env.blobs.list_keys(prefix) == [paths.artifact_key(prefix, name) for name in FILES]
    ri = run.run_info
    assert ri["evaluation"]["code_version"] == "abc123"
    assert ri["evaluation"]["preset"] == "default"
    assert ri["evaluation"]["routes"] and ri["evaluation"]["pack"]["id"]
    assert ri["evaluation"]["pack"]["version"] and ri["evaluation"]["pack"]["hash"]
    assert ri["evaluation"]["prompt_hashes"]
    assert ri["engine"] == "miti"
    assert ri["miti"] and set(ri) == {"engine", "evaluation", "miti", "usage", "validation"}
    assert ri["validation"] == {"attempts": 1}
    assert run.validation.attempts == 1

    r = await env.c.get(f"/v1/sessions/{sid}/reports/1", headers=env.h)
    assert r.status_code == 200
    header = r.json()["report"]["header"]
    assert header["code_version"] == "abc123" and header["preset"] == "default"
    assert header["stt"] == sessions_docs.get_session(env.db, env.uid, sid).stt.run.model_dump()
    assert r.json()["report"]["run_info"] == {k: ri[k] for k in ("evaluation", "miti")}


async def test_no_rating_run_leaves_the_same_artifacts(env):
    sid = await env.run(None)
    (run,) = run_docs.list_runs(env.db, env.uid, sid)
    assert run.status == "done"
    prefix = artifact_prefix(env, run)
    assert env.blobs.list_keys(prefix) == [paths.artifact_key(prefix, name) for name in FILES]
    report = (await env.c.get(f"/v1/sessions/{sid}/reports/1", headers=env.h)).json()["report"]
    assert report["scorecard"] and report["run_info"]
