"""Classify clinician parts in context and rate globals across the selected turns."""

import asyncio

from onolys_engine.implementation.core.runner import step
from onolys_engine.implementation.core.state import Part, RoleTurn, State
from onolys_engine.implementation.llm import DecisionQuestion, DecisionRequest, LLMError
from onolys_engine.implementation.scoring.result import (
    Classifier,
    ClassifierDecision,
    ClassifierPart,
    GlobalScore,
)
from onolys_engine.implementation.steps.code.llm_code import instance_from_part
from onolys_engine.implementation.steps.common.prompt import items_of, read_prompt, role_label
from onolys_engine.implementation.utils.constants import (
    JEV_CODE_PROMPT,
    JEV_GLOBALS_UNIT,
    JEV_NO_CODE,
    JEV_PART_UNIT,
    ROLE_OTHER,
    ROLE_SUBJECT,
)
from onolys_engine.implementation.utils.errors import StepFailed


def _speaker_line(speaker: str, text: str) -> str:
    """Put a capitalized role before the text and join its lines with spaces."""
    return f"{speaker.capitalize()}: " + " ".join(text.splitlines())


def _winning_label(question: DecisionQuestion, probabilities: dict[str, float]) -> str:
    # max keeps the first tied label, so iterate in the requested order.
    """Pick the highest probability, breaking ties in the order choices were supplied."""
    return max(
        (label for label, _ in question.choices if label in probabilities),
        key=probabilities.__getitem__,
    )


def _part_input(part: Part, window: list[RoleTurn], roles: dict[str, str]) -> str:
    """Slice the target using its original offsets, then render the surrounding turns with
    target brackets, role prefixes, and folded lines."""
    lines = []
    for rt in window:
        # Reserve ASCII brackets for the marker while keeping character offsets valid.
        text = rt.turn.text.replace("[", "［").replace("]", "］")
        if rt.turn.id == part.turn_id:
            text = f"{text[:part.start]}[[{text[part.start:part.end]}]]{text[part.end:]}"
        lines.append(_speaker_line(roles[rt.role], text))
    return "\n".join(lines)


@step("code.jev", reads={"parts", "turns", "request"}, writes={"instances", "classifier"},
      needs={"parts"}, coder=True)
async def code_jev(state: State, context_before: int, context_after: int) -> State:
    """Classify all parts concurrently and publish their decisions in transcript order."""
    ctx = state.ctx
    data = ctx.protocol.data
    instructions, none_description = read_prompt(ctx, JEV_CODE_PROMPT).strip().split("\n\n", 1)
    choices = [(item["id"], item["definition"]) for item in items_of(data, "count")]
    choices.append((JEV_NO_CODE, none_description))
    question = DecisionQuestion(name="code", instructions=instructions, choices=choices)
    roles = {role: role_label(data, role) for role in (ROLE_SUBJECT, ROLE_OTHER)}
    turn_indexes = {rt.turn.id: i for i, rt in enumerate(state.turns)}

    async def classify(part: Part) -> ClassifierPart:
        i = turn_indexes[part.turn_id]
        window = state.turns[max(0, i - context_before):i + context_after + 1]
        request = DecisionRequest(
            model=ctx.model,
            input=_part_input(part, window, roles),
            questions=[question],
            unit=JEV_PART_UNIT,
            deadline=ctx.deadline,
        )
        result = await ctx.llm.decide(request, ctx.metrics)
        probabilities = result.answers[question.name].probabilities
        return ClassifierPart(
            id=part.id, turn_id=part.turn_id, start=part.start, end=part.end,
            label=_winning_label(question, probabilities), probabilities=probabilities,
        )

    try:
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(classify(part)) for part in state.parts]
    except* LLMError as errors:
        raise StepFailed("code.jev could not classify a part") from errors

    decisions = [task.result() for task in tasks]
    instances = []
    for index, (part, decision) in enumerate(zip(state.parts, decisions, strict=True), 1):
        code = None if decision.label == JEV_NO_CODE else decision.label
        instance = instance_from_part(part, code)
        instance.id = f"i{index}"
        instances.append(instance)
    state.instances = instances
    state.classifier = Classifier(parts=decisions, globals={})
    return state


@step(
    "jev.rate_globals", reads={"turns", "request", "classifier"},
    writes={"scores", "poor_practice", "classifier"}, needs={"classifier"},
)
async def rate_globals(state: State) -> State:
    """Rate every global from the selected span in one classifier request."""
    ctx = state.ctx
    data = ctx.protocol.data
    questions = []
    for item in items_of(data, "global"):
        levels = data["levels"][item["id"]]
        questions.append(DecisionQuestion(
            name=item["id"],
            instructions=item["definition"],
            choices=[(str(level), description) for level, description in sorted(levels.items())],
        ))

    transcript = "\n".join(
        _speaker_line(role_label(data, rt.role), rt.turn.text) for rt in state.turns
    )
    if goal := state.request.change_goal:
        transcript = f"Change goal: {goal}\n\n{transcript}"
    request = DecisionRequest(
        model=ctx.model, input=transcript, questions=questions,
        unit=JEV_GLOBALS_UNIT, deadline=ctx.deadline,
    )
    try:
        result = await ctx.llm.decide(request, ctx.metrics)
    except LLMError as exc:
        raise StepFailed("jev.rate_globals could not rate the globals") from exc

    decisions = {}
    scores = {}
    for question in questions:
        probabilities = result.answers[question.name].probabilities
        label = _winning_label(question, probabilities)
        level = int(label)
        decisions[question.name] = ClassifierDecision(label=label, probabilities=probabilities)
        scores[question.name] = GlobalScore(
            score=level, raw_score=level, source="model", reason="", evidence=[],
        )

    parts = state.classifier.parts if state.classifier is not None else []
    state.classifier = Classifier(parts=parts, globals=decisions)
    state.scores = scores
    state.poor_practice = dict.fromkeys(scores, False)
    return state
