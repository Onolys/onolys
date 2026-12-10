"""The error code registry is the one source of every public code."""

import re
from pathlib import Path

import pytest

from onolys_api.utils.constants import FAILURE_PERMANENT, FAILURE_TRANSIENT, FAILURE_USER_FILE
from onolys_api.utils.error_codes import RETRYABLE_CODES, ErrorCode
from onolys_api.utils.errors import ERROR_CODES, ErrorDetailModel

pytestmark = pytest.mark.unit

# The wire values of the public contract never change.
CONTRACT_CODES = (
    "unsupported_media_type", "empty_transcript", "invalid_coded_span", "session_too_long",
    "transcript_invalid", "transcript_too_large", "invalid_parameters", "output_invalid",
    "body_too_large", "rate_limited", "not_found", "method_not_allowed", "cors_rejected",
    "request_rejected", "upstream_unavailable", "deadline_exceeded", "internal_error",
    "run_failed", "unauthenticated", "forbidden", "invalid_state", "change_goal_required", "rating_final",
    "unsupported_audio", "audio_too_long", "audio_too_large", "audio_unreadable", "no_speech",
    "speakers_not_separated", "transcription_failed", "rating_invalid", "monthly_cap_reached",
    "interview_cap_reached", "email_unverified", "conflict", "interview_too_long",
    "email_unavailable", "feature_disabled", "no_access", "provider_credits_exhausted",
    "clinician_detection_failed",
    "email_unconfigured", "email_send_failed", "auth_links_failed", "enqueue_failed",
    "configuration_error", "attempts_exhausted", "scheduler_error",
)


def test_every_contract_code_is_in_the_registry_in_order():
    assert tuple(m.code for m in ErrorCode) == CONTRACT_CODES
    assert ERROR_CODES == CONTRACT_CODES


@pytest.mark.parametrize("member", list(ErrorCode), ids=lambda m: m.name)
def test_member_shape(member):
    assert member.name == member.code.upper()
    assert member.code == member.code.lower()
    assert member.message.strip()
    assert 400 <= member.http_status <= 599
    assert member.category in {FAILURE_TRANSIENT, FAILURE_PERMANENT, FAILURE_USER_FILE}
    assert isinstance(member.refund, bool)
    assert isinstance(member.job_only, bool) and isinstance(member.eval_error, bool)
    assert isinstance(member.log_only, bool)
    assert not (member.eval_error and member.job_only)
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
    assert RETRYABLE_CODES == {
        "upstream_unavailable", "deadline_exceeded", "rate_limited", "enqueue_failed",
        "scheduler_error",
    }


def test_category_reads_the_registry():
    assert ErrorCode.NO_SPEECH.category == FAILURE_USER_FILE
    assert ErrorCode.TRANSCRIPTION_FAILED.category == FAILURE_PERMANENT
    assert ErrorCode.UPSTREAM_UNAVAILABLE.category == FAILURE_TRANSIENT


def test_refund_is_everything_but_no_speech():
    no_refund = {m.code for m in ErrorCode if not m.refund}
    assert no_refund == {"no_speech"}
    for code in (
        "audio_unreadable", "unsupported_audio", "audio_too_large", "audio_too_long",
        "interview_too_long", "speakers_not_separated", "session_too_long",
        "invalid_coded_span", "invalid_parameters",
    ):
        assert ErrorCode(code).refund


DOC = Path(__file__).resolve().parents[4] / "docs/onolys/reference/error-codes.md"
ROW = re.compile(r"^\| `(\w+)` \| (\d{3}) \| `(\w+)` \| (.+?) \| (Yes|No|n\.a\.) \| ", re.M)


def _doc_rows() -> dict[str, tuple[int, str, str, str]]:
    """code -> (http status, category, message, refund cell) from the doc's `## Codes` table."""
    text = DOC.read_text()
    section = text.split("\n## Codes\n", 1)[1].split("\n## ", 1)[0]
    rows = {m[1]: (int(m[2]), m[3], m[4], m[5]) for m in ROW.finditer(section)}
    assert len(rows) == section.count("\n| `"), "a table row did not parse"
    return rows


def test_error_codes_doc_table_matches_the_registry():
    rows = _doc_rows()
    assert set(rows) == {m.code for m in ErrorCode}
    for member in ErrorCode:
        status, category, message, refund = rows[member.code]
        assert status == member.http_status, member.code
        assert category == member.category, member.code
        assert message == member.message, member.code
        # `n.a.` (a request error: no session, no unit): the doc says the registry flag is not
        # read, so it must stay the default, `refund=True`; only `no_speech` is `No`
        expected = {"Yes": True, "No": False, "n.a.": True}[refund]
        assert member.refund is expected, member.code


def test_eval_error_codes_are_the_eval_only_ones():
    assert {m.code for m in ErrorCode if m.eval_error} == {
        "empty_transcript", "transcript_invalid", "transcript_too_large",
        "enqueue_failed", "configuration_error", "attempts_exhausted", "scheduler_error",
    }


def test_log_only_codes_are_the_email_log_codes():
    assert {m.code for m in ErrorCode if m.log_only} == {
        "email_unconfigured", "email_send_failed", "auth_links_failed",
    }
