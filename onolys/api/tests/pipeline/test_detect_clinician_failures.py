"""R6: how a failed clinician detection maps to a public code."""


import pytest
from onolys_engine import (
    LLMBadOutput,
    LLMCreditsExhausted,
    LLMError,
    LLMRateLimited,
    LLMTimeout,
    LLMUnavailable,
    TranscriptTurn,
)

from onolys_api.pipeline.engine import detect_clinician
from onolys_api.tasks.errors import PermanentError, classify
from onolys_api.utils.error_codes import ErrorCode

CODE = ErrorCode.CLINICIAN_DETECTION_FAILED
TURNS = [
    TranscriptTurn(id="t1", speaker="S1", text="How are you feeling about changing this?"),
    TranscriptTurn(id="t2", speaker="S2", text="I drink most nights and I am not sure."),
]


class FailingLLM:
    def __init__(self, exc: BaseException) -> None:
        self.exc = exc

    async def decide(self, request, metrics=None):
        raise self.exc


def _status(status, cls=LLMUnavailable):
    e = cls("x")
    e.http_status = status
    return e


async def _detect(exc, turns=TURNS):
    return await detect_clinician(turns, llm=FailingLLM(exc))


TRANSIENT = [
    LLMTimeout("x"),
    LLMRateLimited("x"),
    LLMUnavailable("x"),
    _status(500),
    _status(503),
    _status(529),
]
PERMANENT = [LLMBadOutput("x"), _status(400), _status(401), _status(404)]


@pytest.mark.parametrize("exc", TRANSIENT, ids=lambda e: f"{type(e).__name__}-{e.http_status}")
async def test_transient_failures_propagate_unchanged(exc):
    with pytest.raises(LLMError) as got:
        await _detect(exc)
    assert got.value is exc
    assert classify(got.value).kind == "transient"


@pytest.mark.parametrize("exc", PERMANENT, ids=lambda e: f"{type(e).__name__}-{e.http_status}")
async def test_permanent_llm_failures_become_clinician_detection_failed(exc):
    with pytest.raises(PermanentError) as got:
        await _detect(exc)
    assert got.value.code == CODE


async def test_single_speaker_input_error_becomes_clinician_detection_failed():
    with pytest.raises(PermanentError) as got:
        await _detect(LLMTimeout("unused"), turns=TURNS[:1])
    assert got.value.code == CODE


async def test_credits_exhausted_passes_through():
    exc = LLMCreditsExhausted("x")
    with pytest.raises(LLMCreditsExhausted) as got:
        await _detect(exc)
    assert got.value is exc
    assert classify(got.value).code == ErrorCode.PROVIDER_CREDITS_EXHAUSTED


def test_code_is_permanent_generic_and_refunded():
    assert CODE.category == "permanent_internal"
    assert CODE.message == ErrorCode.INTERNAL_ERROR.message.replace("Try again, or start a new session.", "Run again.")
    assert CODE.refund is True


async def test_returns_speaker_and_the_session_doc_record():
    from onolys_engine import fixture_client

    from onolys_api.utils.constants import MITI_EVALUATION

    speaker, record = await detect_clinician(TURNS, llm=fixture_client(MITI_EVALUATION))
    assert speaker in {"S1", "S2"}
    assert set(record) == {"speaker", "model", "metrics"}
    assert record["speaker"] == speaker
