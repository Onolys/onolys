"""Offline hand counts and repeated coding of short answers to reflections."""

import json

import pytest
import yaml
from helpers.equivalence import FIX, RESPONSES, run_case

from onolys_engine import Engine, FixtureClient, RunOptions, RunRequest, Transcript

pytestmark = pytest.mark.unit


async def test_reflection_answer_matches_hand_written_oracle(tmp_path):
    result, client = await run_case("reflection_answer", tmp_path)
    oracle = yaml.safe_load((FIX / "expected.yaml").read_text())["fixtures"]["reflection_answer"]
    run = result.artifacts["code"]["results"][0]
    assert run["counts"] == oracle["counts"]
    assert {k: v["value"] for k, v in run["summaries"].items()} == oracle["summaries"]
    grouped = {}
    for instance in run["instances"]:
        grouped.setdefault(instance["volley_id"], [])
        if instance["turn_id"] not in grouped[instance["volley_id"]]:
            grouped[instance["volley_id"]].append(instance["turn_id"])
    assert list(grouped) == oracle["split_volleys"]["ids"]
    assert list(grouped.values()) == oracle["split_volleys"]["turn_ids"]
    assert len(client.received) == 4  # code, globals, reflection judge, tips


async def test_repeated_runs_code_the_same_original_volleys():
    replies = json.loads((RESPONSES / "reflection_answer.json").read_text())

    def reply(req):
        name = req.response_model.__name__
        key = {"CodeResponse": "miti_code:r0:b1", "GlobalsResponse": "miti_globals:r0:g",
               "TipsResponse": "tips:r0", "ReflectionsResponse": "miti_reflections:r0"}[name]
        return replies[key]

    client = FixtureClient(replies=reply)
    transcript = Transcript.model_validate_json((FIX / "reflection_answer.json").read_text())
    result = await Engine.load("miti").run(RunRequest(
        transcript=transcript, speaker_map={"subject": "A", "other": "B"},
        change_goal="walk during lunch breaks", n_runs=3), RunOptions(llm=client))
    assert [r["counts"]["sr"] for r in result.artifacts["code"]["results"]] == [2, 2, 2]
    coding = [r for r in client.received if r.response_model.__name__ == "CodeResponse"]
    assert len(coding) == 3 and len(client.received) == 10  # 3 x (code, globals, judge) + tips
    assert len({FixtureClient.key_for(r) for r in coding}) == 1
    assert all({t["volley_id"] for t in json.loads(r.messages[-1].content)["turns"]
                if "volley_id" in t} == {"v1", "v2", "v3", "v4"} for r in coding)
