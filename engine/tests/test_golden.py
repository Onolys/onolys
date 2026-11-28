"""Golden parity: the engine on good_practice, with code and globals replayed from the recorded
replies (`fixtures/golden/good_practice`, stored under the key of the request they answer) and
tips answered with the golden report's own tips, equals `report_no_rating.json` after masking
the provenance."""

import json
from pathlib import Path

import jsonschema
import pytest
from helpers.equivalence import masked
from helpers.report_fixtures import API_LOCAL_SCHEMA, REPORT_SCHEMA

from onolys_engine import Engine, RunOptions, RunRequest, Transcript
from onolys_engine.constants import EVALUATIONS_DIR
from onolys_engine.llm import FixtureClient

pytestmark = pytest.mark.unit

FIX = EVALUATIONS_DIR / "miti" / "fixtures"
GOLD = FIX / "golden" / "good_practice"
GOLDEN_REPORT = json.loads((FIX / "evaluation" / "report_no_rating.json").read_text("utf-8"))
SMAP = {"subject": "A", "other": "B"}
GOAL = "walk more during the working week"


def tips_reply(req):
    """Golden tips; every other request is answered from the recorded files."""
    if req.response_model.__name__ == "TipsResponse":
        tips = [
            {**t, "quote": {"turn_id": t["quote"]["turn_id"], "text": t["quote"]["text"]}}
            for t in GOLDEN_REPORT["tips"]
        ]
        return {"tips": tips}
    return None


async def run() -> tuple[dict, FixtureClient]:
    transcript = Transcript.model_validate(json.loads((FIX / "good_practice.json").read_text("utf-8")))
    client = FixtureClient(GOLD, replies=tips_reply)
    request = RunRequest(transcript=transcript, speaker_map=SMAP, change_goal=GOAL)
    result = await Engine.load("miti").run(request, RunOptions(llm=client, request_id="req-golden"))
    return json.loads(json.dumps(result.output)), client


async def test_engine_matches_the_golden_report_after_masking():
    got, _ = await run()
    assert masked(got) == masked(GOLDEN_REPORT)


async def test_golden_report_validates_against_both_report_schemas():
    got, _ = await run()
    for path in (REPORT_SCHEMA, API_LOCAL_SCHEMA):
        validator = jsonschema.Draft202012Validator(json.loads(Path(path).read_text("utf-8")))
        assert list(validator.iter_errors(got)) == [], path
        assert list(validator.iter_errors(GOLDEN_REPORT)) == [], path


async def test_recorded_files_are_keyed_by_the_requests_the_engine_sends():
    """Freezes the exact request hashes, prompt wording included. Re-key with
    `engine/tools/regen_goldens.py` after an intended prompt change."""
    _, client = await run()
    sent = {
        FixtureClient.key_for(r)
        for r in client.received
        if r.response_model.__name__ != "TipsResponse"
    }
    assert sent == {p.stem for p in GOLD.glob("*.json")} and len(sent) == 2


async def test_tips_without_a_recording_still_come_from_the_given_replies():
    got, client = await run()
    assert len(got["tips"]) >= 3 and "tips_failed" not in [w["code"] for w in got["warnings"]]
