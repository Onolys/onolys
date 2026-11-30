"""Classify each clinician part using its surrounding turns."""

import asyncio

from onolys_engine.constants import (
    JEV_CODE_PROMPT,
    JEV_NO_CODE,
    JEV_PART_UNIT,
    ROLE_OTHER,
    ROLE_SUBJECT,
)
from onolys_engine.errors import StepFailed
from onolys_engine.llm import DecisionQuestion, DecisionRequest, LLMError
from onolys_engine.runner import step
from onolys_engine.scoring.result import Classifier, ClassifierPart
from onolys_engine.state import Part, RoleTurn, State
from onolys_engine.steps.llm_code import instance_from_part
from onolys_engine.steps.prompt import items_of, read_prompt, role_label


def _part_input(part: Part, window: list[RoleTurn], roles: dict[str, str]) -> str:
    lines = []
    for rt in window:
        text = rt.turn.text
        if rt.turn.id == part.turn_id:
            text = f"{text[:part.start]}[[{text[part.start:part.end]}]]{text[part.end:]}"
        lines.append(f"{roles[rt.role]}: " + " ".join(text.splitlines()))
    return "\n".join(lines)


@step("code.jev", reads={"parts", "turns", "request"}, writes={"instances", "classifier"})
async def code_jev(state: State, context_before: int, context_after: int) -> State:
    """Classify all parts concurrently and publish their decisions in transcript order."""
    ctx = state.ctx
    data = ctx.protocol.data
    instructions, none_description = read_prompt(ctx, JEV_CODE_PROMPT).strip().split("\n\n", 1)
    choices = [(item["id"], item["definition"]) for item in items_of(data, "count")]
    choices.append((JEV_NO_CODE, none_description))
    question = DecisionQuestion(name="code", instructions=instructions, choices=choices)
    roles = {role: role_label(data, role).capitalize() for role in (ROLE_SUBJECT, ROLE_OTHER)}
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
        # max keeps the first tied label, so iterate in protocol order.
        label = max(
            (label for label, _ in choices if label in probabilities),
            key=probabilities.__getitem__,
        )
        return ClassifierPart(
            id=part.id, turn_id=part.turn_id, start=part.start, end=part.end,
            label=label, probabilities=probabilities,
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
