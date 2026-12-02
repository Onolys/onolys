"""The classifier evaluation produces a shared MITI report from scripted decisions."""

import json

import pytest
from helpers.report_fixtures import REPORT_SCHEMA
from jsonschema import validate

from onolys_engine import Engine, FixtureClient, RunOptions, RunRequest, Transcript
from onolys_engine.implementation.llm import DecisionRequest, MetricsCollector
from onolys_engine.implementation.utils.errors import SessionTooLong

pytestmark = pytest.mark.unit

GLOBAL_ANSWERS = {
    "cct": {"choice": "4", "probabilities": {"4": 0.2, "5": 0.8}},
    "sst": {"choice": "2", "probabilities": {"2": 1.0}},
    "partnership": {"choice": "3", "probabilities": {"3": 1.0}},
    "empathy": {"choice": "4", "probabilities": {"4": 1.0}},
}
PART_ANSWERS = {
    "When would you walk?": ("question", {"question": 0.75, "none": 0.25}),
    "The park opens at six.": ("gi", {"gi": 0.8, "none": 0.2}),
    "It takes ten minutes.": ("gi", {"gi": 0.9, "none": 0.1}),
    "You want a regular routine.": ("sr", {"sr": 0.8, "none": 0.2}),
    "Okay.": ("none", {"none": 0.6, "gi": 0.4}),
    "Take care.": ("none", {"none": 1.0}),
}


def _reply(request):
    assert isinstance(request, DecisionRequest)
    if request.unit == "jev-globals":
        return GLOBAL_ANSWERS
    assert request.unit == "jev-part"
    part_text = request.input.split("[[", 1)[1].split("]]", 1)[0]
    label, probabilities = PART_ANSWERS[part_text]
    return {"code": {"choice": label, "probabilities": probabilities}}


@pytest.fixture
def session():
    turns = [
        ("b1", "B", "I want to walk more often."),
        ("a1", "A", "When would you walk?"),
        ("b2", "B", "I could go before work."),
        ("a2", "A", "The park opens at six. It takes ten minutes."),
        ("b3", "B", "I would like to make it a habit."),
        ("a3", "A", "You want a regular routine."),
        ("a4", "A", "Okay."),
        ("a5", "A", "Take care."),
    ]
    return RunRequest(
        transcript=Transcript(
            duration_ms=20 * 60 * 1000,
            turns=[{"id": id_, "speaker": speaker, "text": text} for id_, speaker, text in turns],
        ),
        speaker_map={"subject": "A", "other": "B"},
        change_goal="Walk before work",
        model="jev-1.14.0",
    )


async def test_classifier_reports_every_part_and_one_set_of_globals(session):
    client = FixtureClient(replies=_reply)
    metrics = MetricsCollector()
    engine = Engine.load("miti-jev")
    request = session.model_copy(update={"n_runs": 3})
    result = await engine.run(request, RunOptions(llm=client, metrics=metrics))

    report = result.output
    schema = json.loads(REPORT_SCHEMA.read_text(encoding="utf-8"))
    assert engine.output_schema() == schema
    validate(report, schema)
    assert report["tips"] == []
    assert request.n_runs == 3
    code = result.artifacts["code"]
    assert code["n_runs"] == 1
    run, = code["results"]

    classifier = report["classifier"]
    parts = classifier["parts"]
    expected_parts = [
        ("p2.1", "a1", 0, 20),
        ("p4.1", "a2", 0, 22),
        ("p4.2", "a2", 23, 44),
        ("p6.1", "a3", 0, 27),
        ("p7.1", "a4", 0, 5),
        ("p8.1", "a5", 0, 10),
    ]
    assert [(p["id"], p["turn_id"], p["start"], p["end"]) for p in parts] == expected_parts
    turns = {turn.id: turn.text for turn in session.transcript.turns}
    for part in parts:
        text = turns[part["turn_id"]][part["start"]:part["end"]]
        label, probabilities = PART_ANSWERS[text]
        assert (part["label"], part["probabilities"]) == (label, probabilities)
        assert sum(part["probabilities"].values()) == pytest.approx(1)
    assert [i["code"] for i in run["instances"]] == ["question", "gi", "gi", "sr", None, None]
    assert [i["rationale"] for i in run["instances"]] == [""] * len(parts)
    assert run["counts"]["gi"] == 1

    globals_ = {row["item_id"]: row["onolys"] for row in report["globals"]}
    assert globals_.keys() == classifier["globals"].keys() == GLOBAL_ANSWERS.keys()
    for item, global_ in globals_.items():
        probabilities = GLOBAL_ANSWERS[item]["probabilities"]
        label = max(probabilities, key=probabilities.__getitem__)
        decision = classifier["globals"][item]
        assert decision == {"label": label, "probabilities": probabilities}
        assert sum(decision["probabilities"].values()) == pytest.approx(1)
        assert (global_["score"], global_["source"]) == (int(label), "model")
        assert (global_["reason"], global_["evidence"]) == ("", [])

    assert [req.unit for req in client.received] == ["jev-part"] * len(parts) + ["jev-globals"]
    assert all(req.model == session.model for req in client.received)
    assert len(metrics.records) == result.run_info.usage.calls == len(parts) + 1
    assert report["run_info"]["miti"]["usage"]["calls"] == len(parts) + 1
    assert report["run_info"]["evaluation"]["usage"]["calls"] == 0


async def test_classifier_rejects_a_session_over_the_mission_limit_before_classification(session):
    session.transcript.duration_ms = 25 * 60 * 1000 + 1
    engine = Engine.load("miti-jev")
    client = FixtureClient(replies=_reply)

    with pytest.raises(SessionTooLong, match="longer than 25 min"):
        engine.check_input(session.transcript, None)
    with pytest.raises(SessionTooLong, match="longer than 25 min"):
        await engine.run(session, RunOptions(llm=client))

    assert client.received == []
