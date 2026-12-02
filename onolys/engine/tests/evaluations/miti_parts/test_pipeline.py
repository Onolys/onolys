"""Part coding uses the shared MITI rules and carries part evidence into the report."""

import json

import pytest
from helpers.report_fixtures import REPORT_SCHEMA
from jsonschema import validate

from onolys_engine import Engine, FixtureClient, RunOptions, RunRequest, Transcript
from onolys_engine.implementation.utils.errors import StepFailed

pytestmark = pytest.mark.unit

PART_CODES = {
    "p1.1": "gi",
    "p1.2": "gi",
    "p1.3": "sr",
    "p1.4": "cr",
    "p1.5": "persuade",
    "p1.6": "persuade_permission",
    "p2.1": "cr",
    "p2.2": None,
    "p4.1": "cr",
    "p6.1": "question",
    "p8.1": None,
}
REFLECTION = "Work has left you little time for yourself."
QUESTION = "When would you like to walk?"


def _reply(request):
    kind = request.response_model.__name__
    if kind == "PartResponse":
        # Reply order must not affect which duplicate is counted.
        return {"parts": [{"id": part, "code": PART_CODES[part]} for part in reversed(PART_CODES)]}
    if kind == "GlobalsResponse":
        return {"globals": {
            item: {
                "score": 5 if item == "cct" else 3,
                "reason": "The clinician discussed walking.",
                "evidence": [{"turn_id": "a4", "quote": QUESTION}] if item == "cct" else [],
                "poor_practice_cited": [
                    {"turn_id": "a1", "quote": "You should start tonight."}
                ] if item == "cct" else [],
            }
            for item in ("cct", "sst", "partnership", "empathy")
        }}
    if kind == "TipsResponse":
        return {"tips": [
            {
                "item_id": item,
                "observation": "Try inviting the client to choose a next step.",
                "quote": {"turn_id": turn, "text": quote},
                "alternative": "What would make a short walk possible?",
                "why_it_matters": "This helps the client make a plan that fits.",
            }
            for item, turn, quote in (
                ("cr", "a1", "Walking sounds like a way to unwind."),
                ("cr", "a3", REFLECTION),
                ("question", "a4", QUESTION),
            )
        ]}
    raise AssertionError(f"Unexpected model request: {kind}")


@pytest.fixture
def part_session():
    transcript = Transcript(turns=[
        {"id": "a1", "speaker": "A", "text": (
            "The park opens at six. The trail is flat. You want to walk. "
            "Walking sounds like a way to unwind. You should start tonight. "
            "With your permission, try a short loop."
        )},
        {"id": "a2", "speaker": "A", "text": "A walk would give you a break. Hmm."},
        {"id": "b1", "speaker": "B", "text": "Yeah."},
        {"id": "a3", "speaker": "A", "text": REFLECTION},
        {"id": "b2", "speaker": "B", "text": "I get home pretty late."},
        {"id": "a4", "speaker": "A", "text": QUESTION},
        {"id": "b3", "speaker": "B", "text": "Maybe on Saturday morning."},
        {"id": "a5", "speaker": "A", "text": "Okay."},
    ])
    return RunRequest(
        transcript=transcript,
        speaker_map={"subject": "A", "other": "B"},
        change_goal="Walk more",
    )


async def test_part_codes_share_miti_volley_rules_and_report_evidence(part_session):
    client = FixtureClient(replies=_reply)
    engine = Engine.load("miti-parts")
    result = await engine.run(part_session, RunOptions(llm=client))

    report = result.output
    schema = json.loads(REPORT_SCHEMA.read_text(encoding="utf-8"))
    assert engine.output_schema() == schema
    validate(report, schema)
    assert report["classifier"] is None
    # The short reply after a2 splits its volley, even with an uncoded part after the reflection.
    run, = result.artifacts["code"]["results"]
    assert [(i["turn_id"], i["code"], i["counted"], i["uncounted_reason"], i["volley_id"])
            for i in run["instances"]] == [
        ("a1", "gi", True, None, "v1"),
        ("a1", "gi", False, "duplicate_in_volley", "v1"),
        ("a1", "sr", False, "superseded_by_cr", "v1"),
        ("a1", "cr", True, None, "v1"),
        ("a1", "persuade", False, "superseded_by_persuade_permission", "v1"),
        ("a1", "persuade_permission", True, None, "v1"),
        ("a2", "cr", False, "duplicate_in_volley", "v1"),
        ("a2", None, False, "uncoded", "v1"),
        ("a3", "cr", True, None, "v1.2"),
        ("a4", "question", True, None, "v2"),
        ("a5", None, False, "uncoded", "v3"),
    ]

    retained = {
        "gi": [("a1", 0, 22, "The park opens at six.")],
        "cr": [("a1", 60, 96, "Walking sounds like a way to unwind."), ("a3", 0, 43, REFLECTION)],
        "persuade_permission": [("a1", 123, 162, "With your permission, try a short loop.")],
        "question": [("a4", 0, 28, QUESTION)],
    }
    assert {item: count for item, count in run["counts"].items() if count} == {
        "gi": 1, "cr": 2, "persuade_permission": 1, "question": 1,
    }
    behaviours = {row["item_id"]: row for row in report["behaviours"]}
    assert len(report["behaviours"]) == len(behaviours)
    assert behaviours.keys() == run["counts"].keys()
    for item, row in behaviours.items():
        expected = retained.get(item, [])
        assert row["onolys_count"]["values"] == [len(expected)]
        assert row["instances_total"] == len(expected)
        assert [(i["turn_id"], i["start"], i["end"], i["quote"], i["rationale"])
                for i in row["instances"]] == [(*line, "") for line in expected]

    globals_ = {row["item_id"]: row["onolys"] for row in report["globals"]}
    assert {item: row["score"] for item, row in globals_.items()} == {
        "cct": 4, "sst": 3, "partnership": 3, "empathy": 3,
    }
    assert globals_["cct"]["source"] == "capped"
    assert globals_["cct"]["evidence"] == [
        {"turn_id": "a4", "start": 0, "end": 28, "quote": QUESTION}
    ]

    tip_request, = (r for r in client.received if r.response_model.__name__ == "TipsResponse")
    view = json.loads(tip_request.messages[-1].content)["onolys"]
    assert view["instances"] == [
        {"turn_id": "a1", "code": "gi", "quote": "The park opens at six."},
        {"turn_id": "a1", "code": "cr", "quote": "Walking sounds like a way to unwind."},
        {"turn_id": "a1", "code": "persuade_permission", "quote": "With your permission, try a short loop."},
        {"turn_id": "a3", "code": "cr", "quote": REFLECTION},
        {"turn_id": "a4", "code": "question", "quote": QUESTION},
    ]
    assert [(tip["item_id"], tip["quote"]) for tip in report["tips"]] == [
        ("cr", {"turn_id": "a1", "start": 60, "end": 96, "text": "Walking sounds like a way to unwind."}),
        ("cr", {"turn_id": "a3", "start": 0, "end": 43, "text": REFLECTION}),
        ("question", {"turn_id": "a4", "start": 0, "end": 28, "text": QUESTION}),
    ]
    assert result.run_info.usage.calls == len(client.received) == 3
    assert report["run_info"]["miti"]["usage"]["calls"] == 2
    assert report["run_info"]["evaluation"]["usage"]["calls"] == 1


@pytest.mark.parametrize("n_runs", [1, 2])
async def test_exhausted_part_retry_fails_the_session(part_session, n_runs):
    batch_sizes = []
    model_names = []

    def reply(request):
        name = request.response_model.__name__
        model_names.append(name)
        if name == "PartResponse":
            turns = json.loads(request.messages[-1].content)["turns"]
            batch_sizes.append(sum("id" in part for turn in turns for part in turn.get("parts", [])))
            if n_runs == 1 or len(batch_sizes) > 1:
                return {"parts": []}
        return _reply(request)

    client = FixtureClient(replies=reply)
    engine = Engine.load("miti-parts")
    with pytest.raises(StepFailed, match="invalid model output"):
        await engine.run(part_session.model_copy(update={"n_runs": n_runs}), RunOptions(llm=client))

    assert batch_sizes == [11] * n_runs + [5]
    assert model_names.count("GlobalsResponse") == n_runs
    assert "TipsResponse" not in model_names
