"""State data shapes."""

import pytest

from onolys_engine.constants import SENTENCE_END_ABBREVIATIONS
from onolys_engine.request import RunRequest
from onolys_engine.state import Part, RunCtx, State
from onolys_engine.transcript_v1 import Transcript

pytestmark = pytest.mark.unit


def test_part_text_is_the_turn_slice():
    turn_text = "Yes. Really? Ok"
    part = Part(id="p2.2", turn_id="t2", volley_id="v1", start=5, end=12, text=turn_text[5:12])
    assert part.text == "Really?"
    with pytest.raises(AttributeError):
        part.start = 0  # type: ignore[misc]


def test_state_parts_default_empty():
    state = State(request=RunRequest.model_construct(), transcript=Transcript.model_construct(), ctx=RunCtx())
    assert state.parts == []
    assert state.parts is not State(request=state.request, transcript=state.transcript, ctx=RunCtx()).parts


def test_extra_abbreviations_live_in_constants():
    assert "etc" in SENTENCE_END_ABBREVIATIONS
