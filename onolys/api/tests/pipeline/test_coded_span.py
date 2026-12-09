"""Engine limits and their public failure codes."""

import pytest
from onolys_engine import InvalidCodedSpan, SessionTooLong

from onolys_api.tasks.errors import to_public
from onolys_api.utils.error_codes import ErrorCode

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("exc,code", [(InvalidCodedSpan("private"), ErrorCode.INVALID_CODED_SPAN),
                                     (SessionTooLong("private"), ErrorCode.SESSION_TOO_LONG)])
def test_engine_span_errors_keep_public_code(exc, code):
    assert to_public(exc) == (code, False)


@pytest.mark.parametrize("span,words,duration,allowed", [
    (None, 6000, 1_500_000, True),
    (None, 20_000, 1_500_000, True),
    (None, 2, 1_500_001, False),
    ({"start_turn": 1, "end_turn": 2}, 20_000, 3_600_000, True),
    ({"start_ms": 3_599_999, "end_ms": 3_600_000}, 20_000, 3_600_000, True),
])
def test_only_duration_limits_the_coded_portion_before_a_run(span, words, duration, allowed):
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


MAX_MS = 25 * 60_000


@pytest.mark.parametrize("span,audio_ms,expected", [
    (None, None, None),
    (None, MAX_MS, None),
    (None, MAX_MS + 1, ErrorCode.SESSION_TOO_LONG),
    (None, 10 * 60_000, None),
    ({"start_ms": 0, "end_ms": MAX_MS}, None, None),
    ({"start_ms": 0, "end_ms": MAX_MS + 1}, None, ErrorCode.SESSION_TOO_LONG),
    ({"start_ms": 60_000, "end_ms": 60_000 + MAX_MS + 1}, 90 * 60_000, ErrorCode.SESSION_TOO_LONG),
    ({"start_ms": 60_000, "end_ms": 120_000}, 90 * 60_000, None),
    ({"start_ms": 600_000, "end_ms": 660_000}, 600_000, ErrorCode.INVALID_CODED_SPAN),
    ({"start_ms": 900_000, "end_ms": 960_000}, 600_000, ErrorCode.INVALID_CODED_SPAN),
    ({"start_ms": 540_000, "end_ms": 660_000}, 600_000, None),  # the engine accepts a span that overhangs the end
    ({"start_turn": 0, "end_turn": 5000}, 90 * 60_000, None),  # turn spans need the transcript
    ({"start_turn": 0, "end_turn": 5}, None, None),
])
def test_span_and_duration_are_checked_without_a_transcript(span, audio_ms, expected):
    from onolys_engine import CodedSpan

    from onolys_api.pipeline.engine import coded_span_error

    assert coded_span_error(CodedSpan(**span) if span else None, audio_ms) is expected


async def test_a_bad_run_input_fails_before_any_model_call():
    """The engine's input checks are the first steps of every run: no model is called."""
    import time

    from onolys_engine import FixtureClient, InputError, RunOptions, Transcript

    from onolys_api.pipeline.engine import RealEvaluation

    client = FixtureClient()
    tx = Transcript.model_validate({"turns": [
        {"id": f"t{i}", "speaker": "AB"[i % 2], "text": "a few words here"} for i in range(4)
    ]})
    params = {"change_goal": "cut back", "language": "en", "n_runs": 1, "preset": None,
              "code_version": None}
    evaluation = RealEvaluation(llm_factory=lambda preset: client)
    with pytest.raises(InputError) as err:
        await evaluation.run(
            RunOptions(request_id="r", deadline=time.monotonic() + 60), tx, {"subject": "A"}, params
        )
    assert client.received == []
    assert to_public(err.value) == (ErrorCode.INVALID_PARAMETERS, False)
    assert ErrorCode.INVALID_PARAMETERS.refund
