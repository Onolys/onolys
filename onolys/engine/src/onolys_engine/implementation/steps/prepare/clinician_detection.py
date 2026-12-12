"""Identify the clinician from anonymized opening turns of the two main speakers."""

from typing import Literal

from ...core.clinician_detection import (
    ClinicianDetection,
    ClinicianDetectionResponse,
    detection_needed,
    detection_speakers,
)
from ...core.runner import step
from ...core.state import State
from ...llm import DecisionQuestion, DecisionRequest, Message, send_json
from ...utils.constants import (
    CLINICIAN_DETECTION_WHEN_UNKNOWN,
    DETECT_CLINICIAN_QUESTION,
    DETECT_CLINICIAN_STEP,
    DETECT_CLINICIAN_TURN_CHARS,
    DETECT_CLINICIAN_TURNS,
    DETECT_CLINICIAN_UNIT,
    MODEL_KINDS,
    ROLE_SUBJECT,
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
    if settings["when"] != CLINICIAN_DETECTION_WHEN_UNKNOWN:
        raise ConfigError(
            f"step {DETECT_CLINICIAN_STEP!r}: when must be {CLINICIAN_DETECTION_WHEN_UNKNOWN!r}"
        )


@step(DETECT_CLINICIAN_STEP, reads={"request", "transcript"},
      writes={"clinician_detection", "request"}, check_with=_check_with)
async def detect_clinician(
    state: State, *, model: str, model_kind: Literal[*MODEL_KINDS], prompt: str, when: str,
) -> State:
    """Resolve a missing clinician speaker and pass the assignment to later steps."""
    if not detection_needed(state.request.speaker_map.get(ROLE_SUBJECT), when):
        return state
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
    clinician = names[0] if first_speaker_is == "clinician" else names[1]
    state.clinician_detection = ClinicianDetection(
        speaker=clinician,
        first_speaker_is=first_speaker_is,
        model=used_model,
        probabilities=probabilities,
    )
    state.request = state.request.model_copy(update={
        "speaker_map": {**state.request.speaker_map, ROLE_SUBJECT: clinician},
    })
    return state
