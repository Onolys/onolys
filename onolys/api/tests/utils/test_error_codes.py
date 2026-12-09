"""The error code registry is the one source of every public code."""

import pytest

from onolys_api.tasks.errors import kind_for_code
from onolys_api.utils.constants import FAILURE_PERMANENT, FAILURE_TRANSIENT, FAILURE_USER_FILE
from onolys_api.utils.error_codes import RETRYABLE_CODES, ErrorCode
from onolys_api.utils.errors import ERROR_CODES, ErrorDetailModel

pytestmark = pytest.mark.unit

# The wire values of the public contract at the time the registry was introduced: they never change.
CONTRACT_CODES = (
    "unsupported_media_type", "empty_transcript", "invalid_coded_span", "session_too_long",
    "transcript_invalid", "transcript_too_large", "invalid_parameters", "output_invalid",
    "body_too_large", "rate_limited", "not_found", "method_not_allowed", "cors_rejected",
    "request_rejected", "upstream_unavailable", "deadline_exceeded", "internal_error",
    "run_failed", "unauthenticated", "forbidden", "invalid_state", "rating_final",
    "unsupported_audio", "audio_too_long", "audio_too_large", "audio_unreadable", "no_speech",
    "speakers_not_separated", "transcription_failed", "rating_invalid", "monthly_cap_reached",
    "interview_cap_reached", "email_unverified", "conflict", "interview_too_long",
    "email_unavailable", "feature_disabled", "no_access", "provider_credits_exhausted",
)


def test_every_contract_code_is_in_the_registry_in_order():
    assert tuple(m.code for m in ErrorCode) == CONTRACT_CODES
    assert ERROR_CODES == CONTRACT_CODES


@pytest.mark.parametrize("member", list(ErrorCode), ids=lambda m: m.name)
def test_member_shape(member):
    assert member.name == member.code.upper()
    assert member.code == member.code.lower()
    assert member.message.strip()
    assert member.category in {FAILURE_TRANSIENT, FAILURE_PERMANENT, FAILURE_USER_FILE}
    assert isinstance(member.refund, bool)
    assert ErrorCode.from_code(member.code) is member
    assert ErrorCode(member.code) is member


def test_from_code_unknown_or_missing_is_none():
    assert ErrorCode.from_code("who_knows") is None
    assert ErrorCode.from_code(None) is None
    assert ErrorCode.from_code("") is None


def test_pydantic_literal_accepts_exactly_the_registry():
    for code in CONTRACT_CODES:
        ErrorDetailModel(code=code, message="m")
    with pytest.raises(ValueError):
        ErrorDetailModel(code="nope", message="m")


def test_retryable_codes_are_the_transient_ones():
    assert RETRYABLE_CODES == {"upstream_unavailable", "deadline_exceeded", "rate_limited"}


def test_kind_for_code_reads_the_registry():
    assert kind_for_code("no_speech") == FAILURE_USER_FILE
    assert kind_for_code("transcription_failed") == FAILURE_PERMANENT
    assert kind_for_code("upstream_unavailable") == FAILURE_TRANSIENT


def test_refund_today_is_everything_but_user_file_plus_speakers_and_upload_checks():
    no_refund = {m.code for m in ErrorCode if not m.refund}
    assert no_refund == {"no_speech", "invalid_coded_span", "session_too_long", "invalid_parameters"}
    for code in (
        "audio_unreadable", "unsupported_audio", "audio_too_large", "audio_too_long",
        "interview_too_long", "speakers_not_separated",
    ):
        assert ErrorCode(code).refund
