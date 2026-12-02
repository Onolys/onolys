"""Scripted classifier decisions for transcript parts and globals."""

import asyncio

import pytest
from helpers.builders import turn
from helpers.demo import make_state

from onolys_engine.implementation.core.protocol import load_protocol
from onolys_engine.implementation.core.runner import STEPS
from onolys_engine.implementation.core.state import Part
from onolys_engine.implementation.core.transcript_v1 import Transcript
from onolys_engine.implementation.llm import (
    DecisionRequest,
    FixtureClient,
    LLMBadOutput,
    LLMTimeout,
    MetricsCollector,
)
from onolys_engine.implementation.scoring.provenance import hash_files
from onolys_engine.implementation.scoring.result import Classifier, ClassifierPart
from onolys_engine.implementation.steps.prepare.prepare import mark_roles_step, select_span
from onolys_engine.implementation.steps.score.score import cap, count
from onolys_engine.implementation.utils.constants import EVALUATIONS_DIR
from onolys_engine.implementation.utils.errors import StepFailed

pytestmark = pytest.mark.unit


def part_state(llm, **request):
    turns = [turn(f"t{i}", "A" if i % 2 else "B", f"Turn {i}.") for i in range(11)]
    turns[5].text = "Repeat. Repeat."
    state = make_state(
        EVALUATIONS_DIR / "miti-jev",
        llm=llm,
        metrics=MetricsCollector(),
        protocol=load_protocol("miti-4.2.1"),
        transcript=Transcript(turns=turns),
        speaker_map={"subject": "A", "other": "B"},
        coded_span={"start_turn": 1, "end_turn": 10},
        **request,
    )
    state.ctx.model = "jev-route"
    state.parts = [
        Part("p6.1", "t5", "v3", 0, 7, "Repeat."),
        Part("p6.2", "t5", "v3", 8, 15, "Repeat."),
        Part("p10.1", "t9", "v5", 0, 7, "Turn 9."),
    ]
    return select_span(mark_roles_step(state))


async def test_part_requests_use_ordered_definitions_and_mark_exact_offsets():
    unit = STEPS["code.jev"]
    assert unit.reads == {"parts", "turns", "request"}
    assert unit.writes == {"instances", "classifier"}
    replies = iter([
        {"choice": "gi", "probabilities": {"gi": 0.1, "question": 0.9}},
        {"choice": "question", "probabilities": {"question": 0.5, "gi": 0.5}},
        {"choice": "none", "probabilities": {"none": 0.6, "gi": 0.4}},
    ])
    llm = FixtureClient(replies=lambda _: {"code": next(replies)})
    state = part_state(llm)

    await unit.fn(state, context_before=4, context_after=2)

    assert len(llm.received) == len(state.parts) == 3
    definitions = [
        (item["id"], item["definition"])
        for item in state.ctx.protocol.data["items"] if item["kind"] == "count"
    ]
    prompt_path = "prompts/code.md"
    prompt = state.ctx.folder / prompt_path
    instructions, none_description = prompt.read_text(encoding="utf-8").strip().split("\n\n", 1)
    for req in llm.received:
        assert isinstance(req, DecisionRequest)
        assert (req.model, req.unit, req.deadline) == ("jev-route", "jev-part", state.ctx.deadline)
        question, = req.questions
        assert question.name == "code"
        assert question.instructions == instructions
        assert len(question.choices) == 11
        assert question.choices == [*definitions, ("none", none_description)]

    assert llm.received[0].input == (
        "Clinician: Turn 1.\nClient: Turn 2.\nClinician: Turn 3.\nClient: Turn 4.\n"
        "Clinician: [[Repeat.]] Repeat.\nClient: Turn 6.\nClinician: Turn 7."
    )
    assert llm.received[1].input == llm.received[0].input.replace(
        "[[Repeat.]] Repeat.", "Repeat. [[Repeat.]]"
    )
    assert llm.received[2].input == (
        "Clinician: Repeat. Repeat.\nClient: Turn 6.\nClinician: Turn 7.\n"
        "Client: Turn 8.\nClinician: [[Turn 9.]]"
    )
    assert state.ctx.prompt_hashes == {prompt_path: hash_files([prompt])}
    assert len(state.ctx.metrics.records) == 3

    labels = ["question", "gi", "none"]
    probabilities = [
        {"gi": 0.1, "question": 0.9}, {"question": 0.5, "gi": 0.5}, {"none": 0.6, "gi": 0.4}
    ]
    assert state.classifier.globals == {}
    assert [part.model_dump() for part in state.classifier.parts] == [
        {
            "id": part.id, "turn_id": part.turn_id, "start": part.start, "end": part.end,
            "label": label, "probabilities": probs,
        }
        for part, label, probs in zip(state.parts, labels, probabilities, strict=True)
    ]
    assert [item.id for item in state.instances] == ["i1", "i2", "i3"]
    assert [item.code for item in state.instances] == ["question", "gi", None]
    assert [item.counted for item in state.instances] == [True, True, False]
    assert [item.rationale for item in state.instances] == ["", "", ""]
    assert [(i.turn_id, i.start, i.end, i.quote) for i in state.instances] == [
        (part.turn_id, part.start, part.end, part.text) for part in state.parts
    ]
    assert sum(count(state).counts.values()) == 2


async def test_literal_brackets_leave_one_part_marker_and_preserve_the_quote():
    llm = FixtureClient(replies=lambda _: {
        "code": {"choice": "question", "probabilities": {"question": 1.0}},
    })
    state = part_state(llm)
    state.turns[3].turn.text = "Client [[context]]."
    quote = "[selected]"
    state.turns[4].turn.text = f"prefix [{quote}] suffix"
    start = len("prefix [")
    end = start + len(quote)
    state.parts = [Part("p6.1", "t5", "v3", start, end, quote)]

    await STEPS["code.jev"].fn(state, context_before=1, context_after=0)

    (request,) = llm.received
    assert request.input == (
        "Client: Client ［［context］］.\nClinician: prefix ［[[［selected］]]］ suffix"
    )
    assert request.input.count("[[") == request.input.count("]]") == 1
    (decision,) = state.classifier.parts
    assert (decision.start, decision.end) == (start, end)
    (instance,) = state.instances
    assert (instance.start, instance.end, instance.quote) == (start, end, quote)


async def test_bad_part_retries_once_then_fails_the_step_and_cancels_siblings(monkeypatch):
    attempts = []

    def bad_reply(req):
        attempts.append(req)
        return {"code": {"choice": "unknown", "probabilities": {"unknown": 1.0}}}

    llm = FixtureClient(replies=bad_reply)
    decide_once = llm._decide_once
    siblings_started = []
    siblings_cancelled = []
    hold = asyncio.Event()

    async def hold_sibling(req):
        if "[[Repeat.]] Repeat." in req.input:
            return await decide_once(req)
        siblings_started.append(req)
        try:
            await hold.wait()
        except asyncio.CancelledError:
            siblings_cancelled.append(req)
            raise

    monkeypatch.setattr(llm, "_decide_once", hold_sibling)
    state = part_state(llm)

    with pytest.raises(StepFailed, match=r"code\.jev") as err:
        async with asyncio.timeout(2):
            await STEPS["code.jev"].fn(state, context_before=4, context_after=2)

    cause = err.value.__cause__
    assert isinstance(cause, ExceptionGroup)
    assert any(isinstance(exc, LLMBadOutput) for exc in cause.exceptions)
    assert attempts == [llm.received[0]] * 2
    assert siblings_started == llm.received[1:]
    assert all(req in siblings_cancelled for req in siblings_started)
    assert len(siblings_cancelled) == 2
    assert state.instances == []
    assert state.classifier is None


@pytest.mark.parametrize("change_goal", ["Walk after dinner.", None])
async def test_globals_rate_the_selected_span_in_one_decision(change_goal):
    unit = STEPS["jev.rate_globals"]
    assert unit.reads == {"turns", "request", "classifier"}
    assert unit.writes == {"scores", "poor_practice", "classifier"}
    replies = {
        "cct": {"choice": "4", "probabilities": {"4": 0.2, "5": 0.8}},
        "sst": {"choice": "2", "probabilities": {"2": 1.0}},
        "partnership": {"choice": "3", "probabilities": {"3": 1.0}},
        "empathy": {"choice": "4", "probabilities": {"4": 1.0}},
    }
    llm = FixtureClient(replies=lambda _: replies)
    state = part_state(llm, change_goal=change_goal)
    state.ctx.deadline = asyncio.get_running_loop().time() + 5
    parts = [ClassifierPart(
        id="p6.1", turn_id="t5", start=0, end=7, label="none", probabilities={"none": 1.0}
    )] if change_goal else []
    if parts:
        state.classifier = Classifier(parts=parts, globals={})

    await unit.fn(state)

    req, = llm.received
    assert isinstance(req, DecisionRequest)
    assert (req.model, req.unit, req.deadline) == ("jev-route", "jev-globals", state.ctx.deadline)
    transcript = (
        "Clinician: Turn 1.\nClient: Turn 2.\nClinician: Turn 3.\nClient: Turn 4.\n"
        "Clinician: Repeat. Repeat.\nClient: Turn 6.\nClinician: Turn 7.\n"
        "Client: Turn 8.\nClinician: Turn 9."
    )
    assert req.input == (f"Change goal: {change_goal}\n\n{transcript}" if change_goal else transcript)

    data = state.ctx.protocol.data
    items = [item for item in data["items"] if item["kind"] == "global"]
    assert [q.name for q in req.questions] == ["cct", "sst", "partnership", "empathy"]
    for question, item in zip(req.questions, items, strict=True):
        assert question.instructions == item["definition"]
        assert question.choices == [(str(n), data["levels"][item["id"]][n]) for n in range(1, 6)]

    assert state.poor_practice == dict.fromkeys(replies, False)
    assert state.classifier.parts == parts
    cap(state)
    assert state.warnings == []
    assert len(state.ctx.metrics.records) == 1
    levels = {"cct": 5, "sst": 2, "partnership": 3, "empathy": 4}
    assert {gid: score.model_dump() for gid, score in state.scores.items()} == {
        gid: {"score": level, "raw_score": level, "source": "model", "reason": "", "evidence": []}
        for gid, level in levels.items()
    }
    assert {gid: decision.model_dump() for gid, decision in state.classifier.globals.items()} == {
        gid: {"label": str(level), "probabilities": replies[gid]["probabilities"]}
        for gid, level in levels.items()
    }


@pytest.mark.parametrize("expired", [False, True])
async def test_globals_fail_after_bad_output_retry_or_expired_deadline(expired):
    attempts = []

    def bad_reply(req):
        attempts.append(req)
        return {"cct": {"choice": "5", "probabilities": {"5": 1.0}}}

    llm = FixtureClient(replies=bad_reply)
    state = part_state(llm)
    existing = Classifier(parts=[], globals={})
    state.classifier = existing
    if expired:
        state.ctx.deadline = asyncio.get_running_loop().time() - 1

    with pytest.raises(StepFailed, match=r"jev\.rate_globals") as err:
        await STEPS["jev.rate_globals"].fn(state)

    assert isinstance(err.value.__cause__, LLMTimeout if expired else LLMBadOutput)
    assert len(llm.received) == 1
    assert attempts == llm.received * (0 if expired else 2)
    record, = state.ctx.metrics.records
    assert record["attempts"] == len(attempts)
    assert not record["ok"]
    assert state.classifier is existing
    assert state.scores == state.poor_practice == {}
