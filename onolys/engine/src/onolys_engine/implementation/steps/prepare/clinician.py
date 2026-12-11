"""Identify the clinician from anonymized opening turns of the two main speakers."""

from typing import Literal

from ...core.clinician import ClinicianDetection, ClinicianDetectionResponse, detection_speakers
from ...core.runner import step
from ...core.state import State
from ...llm import DecisionQuestion, DecisionRequest, Message, send_json
from ...utils.constants import (
    DETECT_CLINICIAN_PROMPT,
    DETECT_CLINICIAN_QUESTION,
    DETECT_CLINICIAN_STEP,
    DETECT_CLINICIAN_TURN_CHARS,
    DETECT_CLINICIAN_TURNS,
    DETECT_CLINICIAN_UNIT,
    MODEL_KINDS,
)
from ..common.prompt import output_format, render


@step(DETECT_CLINICIAN_STEP, writes={"clinician_detection"})
async def detect_clinician(
    state: State, *, model: str, model_kind: Literal[*MODEL_KINDS],
) -> State:
    """Ask the configured model about speaker A and map its answer back to a real label."""
    turns = state.transcript.turns
    pair = set(detection_speakers(turns))
    window = [t for t in turns if t.speaker in pair][:DETECT_CLINICIAN_TURNS]
    names = list(dict.fromkeys(t.speaker for t in window))
    if len(names) < 2:  # the other speaker first appears after the window: still B
        names = [*names, *(s for s in pair if s not in names)]
    letters = dict(zip(names, "AB", strict=False))
    text = "\n".join(
        f"{letters[t.speaker]}: " + " ".join(t.text.split())[:DETECT_CLINICIAN_TURN_CHARS]
        for t in window
    )
    instructions = state.ctx.protocol.data["instructions"][DETECT_CLINICIAN_PROMPT]
    probabilities = None
    if model_kind == "classifier":
        question = DecisionQuestion(
            name=DETECT_CLINICIAN_QUESTION,
            instructions=render(instructions, output_format=None).strip(),
            choices=[
                ("clinician", "Speaker A is the clinician and speaker B is the client."),
                ("client", "Speaker A is the client and speaker B is the clinician."),
            ],
        )
        decision = await state.ctx.llm.decide(DecisionRequest(
            model=model, input=text, questions=[question],
            unit=DETECT_CLINICIAN_UNIT, deadline=state.ctx.deadline,
        ), state.ctx.metrics)
        answer = decision.answers[question.name]
        first_speaker_is, probabilities, used_model = (
            answer.choice, answer.probabilities, decision.model,
        )
    else:
        system = render(instructions, output_format=output_format(ClinicianDetectionResponse))
        result = await send_json(
            state.ctx.llm, [Message("system", system), Message("user", text)],
            ClinicianDetectionResponse, model=model, metrics=state.ctx.metrics,
            deadline=state.ctx.deadline, unit=DETECT_CLINICIAN_UNIT,
        )
        first_speaker_is, used_model = result.parsed.first_speaker_is, result.model
    state.clinician_detection = ClinicianDetection(
        speaker=names[0] if first_speaker_is == "clinician" else names[1],
        first_speaker_is=first_speaker_is,
        model=used_model,
        probabilities=probabilities,
    )
    return state
