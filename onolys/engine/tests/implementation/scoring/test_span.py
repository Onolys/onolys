import pytest
from helpers.builders import session

from onolys_engine.implementation.scoring.span import select_coded_span

pytestmark = pytest.mark.unit


def test_whole_default_does_not_choose_window():
    c = select_coded_span(session(1440))
    assert c.mode == "whole" and c.coded_span is None and c.warnings == []


@pytest.mark.parametrize("span", [
    {"start_turn": 2, "end_turn": 5},
    {"start_ms": 0, "end_ms": 60_000},
])
def test_explicit_span_is_kept_and_info_carries_its_bounds(span):
    c = select_coded_span(session(600), span)
    assert c.mode == "explicit" and c.coded_span.model_dump(exclude_none=True) == span
    assert c.info().model_dump(exclude_none=True) == {
        "mode": "explicit", "duration_s": c.duration_s, **span,
    }


@pytest.mark.parametrize("span", [
    {}, {"start_turn": 0}, {"start_turn": -1, "end_turn": 2},
    {"start_turn": 2, "end_turn": 2}, {"start_turn": 0, "end_turn": 11},
    {"start_turn": 0.0, "end_turn": 2}, {"start_turn": False, "end_turn": 2},
    {"start_ms": 0, "end_ms": 60000, "start_turn": 0, "end_turn": 2},
    {"start_ms": 10, "end_ms": 0}, {"from_s": 0, "to_s": 60},
])
def test_invalid_explicit_spans_fail(span):
    from onolys_engine.implementation.utils.errors import InvalidCodedSpan

    with pytest.raises(InvalidCodedSpan, match="invalid_coded_span") as error:
        select_coded_span(session(600), span)
    assert error.value.code == "invalid_coded_span"
