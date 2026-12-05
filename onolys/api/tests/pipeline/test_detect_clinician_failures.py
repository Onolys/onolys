"""R6: how a failed clinician detection maps to a public code."""

from types import SimpleNamespace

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
from onolys_engine.implementation.llm.errors import FixtureMiss

from onolys_api.pipeline.engine import detect_clinician
from onolys_api.tasks.errors import (
    KIND_BY_CODE,
    PUBLIC_MESSAGES,
    PermanentError,
    classify,
    kind_for_code,
)
from onolys_api.usage.charge import refund_applies
from onolys_api.utils.constants import ERROR_INTERNAL
from onolys_api.utils.errors import ERROR_CODES

CODE = "clinician_detection_failed"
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
PERMANENT = [LLMBadOutput("x"), _status(400), _status(401), _status(404), FixtureMiss("x")]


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
    assert classify(got.value).code == "provider_credits_exhausted"


def test_code_is_public_permanent_and_not_user_file():
    assert CODE in ERROR_CODES
    assert PUBLIC_MESSAGES[CODE] == PUBLIC_MESSAGES[ERROR_INTERNAL]
    assert KIND_BY_CODE[CODE] == "permanent_internal"
    assert kind_for_code(CODE) != "user_file"


def test_refund_rule_refunds_it():
    failure = SimpleNamespace(code=CODE, kind=kind_for_code(CODE))
    assert refund_applies(failure) is True


