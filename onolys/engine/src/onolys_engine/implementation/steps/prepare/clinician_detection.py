"""Identify the clinician from anonymized opening turns of the two main speakers."""

from typing import Literal

from ...core.clinician_detection import (
    ClinicianDetection,
    ClinicianDetectionResponse,
    detection_speakers,
)
from ...core.runner import step
from ...core.state import State
from ...llm import DecisionQuestion, DecisionRequest, Message, send_json
from ...utils.constants import (
    CLINICIAN_DETECTION_CONDITIONS,
    DETECT_CLINICIAN_QUESTION,
    DETECT_CLINICIAN_STEP,
    DETECT_CLINICIAN_TURN_CHARS,
    DETECT_CLINICIAN_TURNS,
    DETECT_CLINICIAN_UNIT,
    MODEL_KINDS,
)
from ...utils.errors import ConfigError
from ..common.prompt import output_format, read_prompt, render


def _check_route(model: str, model_kind: str) -> None:
    """Reject an empty model or a model kind the detector cannot call."""
    if not isinstance(model, str) or not model.strip():
        raise ConfigError(f"step {DETECT_CLINICIAN_STEP!r}: model must be a non-empty string")
    if model_kind not in MODEL_KINDS:
        raise ConfigError(
            f"step {DETECT_CLINICIAN_STEP!r}: model_kind must be one of {MODEL_KINDS}"
        )


def _check_with(settings: dict, *, part_mode: bool) -> None:
    """Validate the configured route and role policy while loading this step."""
    _check_route(settings["model"], settings["model_kind"])
    if settings["when"] not in CLINICIAN_DETECTION_CONDITIONS:
        raise ConfigError(
            f"step {DETECT_CLINICIAN_STEP!r}: when must be one of {CLINICIAN_DETECTION_CONDITIONS}"
        )


@step(DETECT_CLINICIAN_STEP, writes={"clinician_detection"}, check_with=_check_with)
async def detect_clinician(
    state: State, *, model: str, model_kind: Literal[*MODEL_KINDS], prompt: str,
    when: Literal[*CLINICIAN_DETECTION_CONDITIONS],
) -> State:
    """Ask the model about speaker A and map its answer back to a real label.

    The caller uses `when` to decide whether the speaker assignment needs detection.
    """
    if state.request.model is not None:
        model = state.request.model
    if state.ctx.clinician_detection_model_kind is not None:
        model_kind = state.ctx.clinician_detection_model_kind
    _check_route(model, model_kind)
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
    instructions = read_prompt(state.ctx, prompt)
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
