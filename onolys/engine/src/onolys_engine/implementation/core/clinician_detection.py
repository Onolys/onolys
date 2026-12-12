"""Shared clinician-detection results and speaker preflight."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

from ..utils.constants import CLINICIAN_DETECTION_WHEN_UNKNOWN, UNKNOWN_SPEAKER
from ..utils.errors import InputError
from .transcript_v1 import TranscriptTurn


class ClinicianDetectionResponse(BaseModel):
    """The model's structured answer about speaker A."""

    model_config = ConfigDict(extra="forbid")

    first_speaker_is: Literal["clinician", "client"]


class ClinicianDetection(ClinicianDetectionResponse):
    """The original speaker label, speaker A's role, the model and any classifier probabilities."""

    speaker: str
    model: str
    probabilities: dict[str, float] | None = None


def detection_needed(clinician: str | None, when: str) -> bool:
    """Apply the detector's policy to the current speaker assignment."""
    return when == CLINICIAN_DETECTION_WHEN_UNKNOWN and not clinician


def detection_speakers(turns: list[TranscriptTurn]) -> list[str]:
    """Find the two main known speakers or reject a transcript with too few candidates."""
    words: dict[str, int] = {}
    for t in turns:
        if t.speaker != UNKNOWN_SPEAKER:
            words[t.speaker] = words.get(t.speaker, 0) + len(t.text.split())
    if len(words) < 2:
        raise InputError("clinician detection needs two distinct speakers")
    return sorted(words, key=lambda s: -words[s])[:2]  # stable: ties by first seen
