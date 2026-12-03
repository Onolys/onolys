"""Engine limits and their public failure codes."""

import pytest
from onolys_engine import InvalidCodedSpan, SessionTooLong

from onolys_api.tasks.errors import to_public

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("exc,code", [(InvalidCodedSpan("private"), "invalid_coded_span"),
                                     (SessionTooLong("private"), "session_too_long")])
def test_engine_span_errors_keep_public_code(exc, code):
    assert to_public(exc) == (code, False)


@pytest.mark.parametrize("span,words,duration,allowed", [
    (None, 6000, 1_500_000, True),
    (None, 6001, 1_500_000, False),
    (None, 2, 1_500_001, False),
    ({"start_turn": 1, "end_turn": 2}, 6001, 3_600_000, True),
    ({"start_ms": 3_599_999, "end_ms": 3_600_000}, 6001, 3_600_000, True),
])
def test_portion_limits_are_checked_by_the_engine_before_a_run(span, words, duration, allowed):
    from onolys_engine import CodedSpan, Transcript

    from onolys_api.pipeline.engine import validate_coded_input
    from onolys_api.utils.errors import ApiError

    tx = Transcript.model_validate({"turns": [
        {"id": "a", "speaker": "A", "text": "word " * (words - 1),
         "start_ms": 0, "end_ms": duration - 1},
        {"id": "b", "speaker": "B", "text": "word",
         "start_ms": duration - 1, "end_ms": duration},
    ]})
    original = tx.model_dump()
    if allowed:
        validate_coded_input(tx, CodedSpan(**span) if span else None)
    else:
        with pytest.raises(ApiError):
            validate_coded_input(tx, CodedSpan(**span) if span else None)
    assert tx.model_dump() == original
