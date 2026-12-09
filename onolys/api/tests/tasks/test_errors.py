"""One table turns any engine exception into one public code."""

import json
import logging

import pytest
from google.api_core.exceptions import (
    FailedPrecondition,
    InvalidArgument,
    NotFound,
    PermissionDenied,
    ServiceUnavailable,
    TooManyRequests,
    Unauthenticated,
)
from helpers.providers import RecordingEvaluation
from onolys_engine import (
    AllRunsFailed,
    ConfigError,
    EngineError,
    InputError,
    InvalidCodedSpan,
    LLMBadOutput,
    LLMCreditsExhausted,
    LLMError,
    LLMRateLimited,
    LLMTimeout,
    LLMUnavailable,
    SessionTooLong,
    StepFailed,
)
from pipeline import test_run
from pipeline.test_run import swap_eval
from utils.test_log import failed

from onolys_api.external.stt.google_chirp import SttProviderError
from onolys_api.runs import docs as run_docs
from onolys_api.sessions import docs as sessions_docs
from onolys_api.tasks.errors import (
    RetryableError,
    classify,
    to_public,
)
from onolys_api.utils.constants import MAX_ATTEMPTS
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.errors import ERROR_CODES, AdapterCode, AdapterError
from tasks import test_worker
from tasks.test_worker import SID, payload, runner_with

env = test_run.env
repo = test_worker.repo
SECRET = "SECRET-transcript-text"
UPSTREAM, DEADLINE, TRANSCRIBE = "upstream_unavailable", "deadline_exceeded", "transcription_failed"
CREDITS = "provider_credits_exhausted"


class UnknownInputError(InputError):
    code = SECRET


# (id, exception factory, stage, attempt, public code, retryable)
CASES = [
    ("input", lambda: InputError(SECRET), "run", 1, "invalid_parameters", False),
    ("input_unknown_code", lambda: UnknownInputError(SECRET), "run", 1, "invalid_parameters", False),
    ("invalid_span", lambda: InvalidCodedSpan(SECRET), "run", 1, "invalid_coded_span", False),
    ("too_long", lambda: SessionTooLong(SECRET), "run", 1, "session_too_long", False),
    ("config", lambda: ConfigError(SECRET), "run", 1, "internal_error", False),
    ("llm_unavailable", lambda: LLMUnavailable(SECRET), "run", 1, UPSTREAM, True),
    ("llm_timeout", lambda: LLMTimeout(SECRET), "run", 1, UPSTREAM, True),
    ("llm_rate_limited", lambda: LLMRateLimited(SECRET, 3.0), "run", 1, UPSTREAM, True),
    ("llm_credits", lambda: LLMCreditsExhausted(SECRET), "run", 1, CREDITS, False),
    ("llm_credits_a2", lambda: LLMCreditsExhausted(SECRET), "run", 2, CREDITS, False),
    ("llm_bad_output", lambda: LLMBadOutput(SECRET), "run", 1, "internal_error", False),
    ("llm_bad_output_a2", lambda: LLMBadOutput(SECRET), "run", 2, "internal_error", False),
    ("deadline_builtin", lambda: TimeoutError(SECRET), "run", 1, DEADLINE, True),
    ("step_failed", lambda: StepFailed(SECRET), "run", 1, "internal_error", False),
    ("all_runs_failed", lambda: AllRunsFailed(SECRET), "run", 1, "internal_error", False),
    ("unknown", lambda: ValueError(SECRET), "run", 1, "internal_error", False),
    ("onolys_base", lambda: EngineError(SECRET), "run", 1, "internal_error", False),
    ("adapter_upstream", lambda: AdapterError(ErrorCode.UPSTREAM_UNAVAILABLE), "run", 1, UPSTREAM, True),
    ("adapter_code", lambda: AdapterError(AdapterCode.EMAIL_SEND_FAILED), "run", 1, "internal_error", False),
    ("run_google_transient", lambda: ServiceUnavailable(SECRET), "run", 1, UPSTREAM, True),
    ("run_google_429", lambda: TooManyRequests(SECRET), "run", 1, UPSTREAM, True),
    ("run_google_transient_last", lambda: ServiceUnavailable(SECRET), "run", 2, UPSTREAM, True),
    ("stt_transient_a1", lambda: ServiceUnavailable(SECRET), "stt", 1, UPSTREAM, True),
    ("stt_429_a1", lambda: TooManyRequests(SECRET), "stt", 1, UPSTREAM, True),
    ("stt_transient_a2", lambda: ServiceUnavailable(SECRET), "stt", 2, UPSTREAM, True),
    ("stt_flagged_a1", lambda: _transient_provider_error(), "stt", 1, UPSTREAM, True),
    ("stt_flagged_a2", lambda: _transient_provider_error(), "stt", 2, UPSTREAM, True),
    ("stt_permanent", lambda: SttProviderError(SECRET), "stt", 1, TRANSCRIBE, False),
    ("stt_permanent_a2", lambda: SttProviderError(SECRET), "stt", 2, TRANSCRIBE, False),
    ("stt_adapter_code", lambda: AdapterError(ErrorCode.TRANSCRIPTION_FAILED), "stt", 1, TRANSCRIBE, False),
    ("stt_adapter_upstream", lambda: AdapterError(ErrorCode.UPSTREAM_UNAVAILABLE), "stt", 1, UPSTREAM, True),
    ("stt_adapter_upstream_a2", lambda: AdapterError(ErrorCode.UPSTREAM_UNAVAILABLE), "stt", 2, UPSTREAM, True),
    ("stt_unknown", lambda: ValueError(SECRET), "stt", 1, "internal_error", False),
    # transcript outcomes carried by adapter codes (checked by the transcribe step)
    ("no_speech", lambda: AdapterError(ErrorCode.NO_SPEECH), "stt", 1, "no_speech", False),
    ("not_separated", lambda: AdapterError(ErrorCode.SPEAKERS_NOT_SEPARATED), "stt", 1,
     "speakers_not_separated", False),
]  # fmt: skip


def _chained(outer, cause):
    try:
        raise cause
    except Exception as c:
        try:
            raise outer from c
        except Exception as e:
            return e


def _context_only(outer, inner):
    try:
        raise inner
    except Exception:
        try:
            raise outer  # implicit __context__, no explicit cause
        except Exception as e:
            return e


CASES += [
    ("all_runs_from_llm_unavailable",
     lambda: _chained(AllRunsFailed(SECRET), LLMUnavailable(SECRET)), "run", 1, UPSTREAM, True),
    ("all_runs_from_llm_timeout",
     lambda: _chained(AllRunsFailed(SECRET), LLMTimeout(SECRET)), "run", 1, UPSTREAM, True),
    ("all_runs_from_onolys_base",
     lambda: _chained(AllRunsFailed(SECRET), EngineError(SECRET)), "run", 1,
     "internal_error", False),
    ("all_runs_context_llm",
     lambda: _context_only(AllRunsFailed(SECRET), LLMUnavailable(SECRET)), "run", 1, UPSTREAM, True),
    ("all_runs_no_cause", lambda: AllRunsFailed(SECRET), "run", 1, "internal_error", False),
    ("all_runs_from_credits",
     lambda: _chained(AllRunsFailed(SECRET), LLMCreditsExhausted(SECRET)), "run", 1, CREDITS, False),
]  # fmt: skip


def _transient_provider_error() -> SttProviderError:
    e = SttProviderError(SECRET)
    e.transient = True  # type: ignore[attr-defined]
    return e


IDS = [c[0] for c in CASES]


@pytest.mark.parametrize("make,stage,code,retryable", [(*c[1:3], *c[4:]) for c in CASES], ids=IDS)
def test_to_public_table(make, stage, code, retryable):
    public, can_retry = to_public(make(), stage=stage)
    assert (public.code, can_retry) == (code, retryable)


def test_every_mapped_code_is_a_public_code_with_fixed_message():
    codes = {c[4] for c in CASES}
    assert codes <= set(ERROR_CODES)
    for code in codes:
        message = ErrorCode(code).message
        assert message and SECRET not in message


def test_message_is_never_the_exception_message():
    code, _ = to_public(InputError(SECRET))
    assert SECRET not in code.message


def test_worker_uses_failure_stage_from_the_handler_policy(repo):
    def reject(_ctx):
        raise InvalidArgument(SECRET)

    runner = runner_with(repo, reject, failure_stage="stt")
    assert runner.handle(payload()).outcome == "failed"
    session = sessions_docs.get_session(repo, test_worker.UID, SID)
    assert session.error.step == "validate" and session.error.code == TRANSCRIBE


# ---- through the handler wrapper: one `status=failed` line, exc_class only, no text ----


@pytest.mark.parametrize("make,stage,attempt,code,retryable", [c[1:] for c in CASES], ids=IDS)
def test_wrapper_records_code_and_one_failed_line(repo, caplog, make, stage, attempt, code,
                                                  retryable):  # fmt: skip
    exc = make()
    step = "transcribe" if stage == "stt" else "validate"

    def fn(ctx):
        raise exc

    kind = step if stage == "stt" else "validate"
    runner = runner_with(repo, fn, kind=kind)

    # the app's attempt counter counts claims: reach attempt N by N-1 earlier deliveries
    # that each claimed, failed transiently and released the record
    def earlier(ctx):
        raise RetryableError(ErrorCode.UPSTREAM_UNAVAILABLE)

    for n in range(attempt - 1):
        assert (
            runner_with(repo, earlier, kind=kind).handle(payload(kind), retry_count=n).outcome
            == "retry"
        )
    caplog.clear()
    with caplog.at_level(logging.INFO):
        r = runner.handle(payload(kind), retry_count=attempt - 1)
    last = attempt >= MAX_ATTEMPTS
    if retryable and not last:
        assert (r.status_code, r.outcome) == (503, "retry") and failed(caplog) == []
        return
    assert (r.status_code, r.outcome) == (200, "failed")
    s = sessions_docs.get_session(repo, test_worker.UID, SID)
    assert s.state == "failed" and s.error.code == code
    (f,) = failed(caplog)
    assert (f["error_code"], f["exc_class"], f["request_id"]) == (code, type(exc).__name__, "req-1")
    assert SECRET not in caplog.text and SECRET not in s.model_dump_json()
    assert SECRET not in json.dumps(sessions_docs.get_status(repo, test_worker.UID, SID).model_dump(mode="json"))


# ---- the run path: stubbed engine raises the engine class; API body carries no message ----


@pytest.mark.parametrize(
    "make,code",
    [
        (lambda: InputError(SECRET), "invalid_parameters"),
        (lambda: AllRunsFailed(SECRET), "internal_error"),
        pytest.param(lambda: LLMUnavailable(SECRET), UPSTREAM),
        (lambda: LLMBadOutput(SECRET), "internal_error"),
        (lambda: StepFailed(SECRET), "internal_error"),
        (lambda: TimeoutError(SECRET), DEADLINE),
        (lambda: LLMCreditsExhausted(SECRET), CREDITS),
    ],
    ids=["input", "all_runs", "llm", "bad_output", "code_pass", "deadline", "credits"],
)
async def test_stubbed_engine_failure_maps_through_run_and_status_body(env, caplog, make, code):
    class Boom(RecordingEvaluation):
        async def run(self, *a, **kw):
            raise make()

    swap_eval(env, Boom())
    with caplog.at_level(logging.INFO):
        sid = await env.finished()
    s = sessions_docs.get_session(env.db, env.uid, sid)
    assert s.state == "failed" and s.error.code == code
    (run,) = run_docs.list_runs(env.db, env.uid, sid)
    assert run.status == "failed" and run.error == code
    (f,) = failed(caplog)
    assert (f["error_code"], f["exc_class"]) == (code, type(make()).__name__)
    assert f["request_id"] and f["run_id"] == run.run_id
    body = (await env.c.get(f"/v1/sessions/{sid}", headers=env.h)).text
    assert SECRET not in body and SECRET not in caplog.text


def test_output_invalid_has_a_fixed_public_message_and_never_retries():
    from onolys_api.tasks.errors import to_public
    from onolys_api.utils.errors import ERROR_CODES

    failure = _output_invalid()
    assert to_public(failure) == (ErrorCode.OUTPUT_INVALID, False)
    assert "output_invalid" in ERROR_CODES
    assert (
        ErrorCode.OUTPUT_INVALID.message
        == "The engine returned an answer that did not match its schema."
    )


# ---- kind per source, stages validate/stt/run ----

T, P, U = "transient", "permanent_internal", "user_file"
INT = "internal_error"


def _wire(result):
    """A `Failure` or `(code, retryable)` pair with the code as its wire string."""
    return (result[0].code, result[1])


def _llm(status=None, etype=None, cls=LLMUnavailable):
    e = cls(SECRET)
    e.http_status, e.error_type = status, etype
    e.provider_error = "503 timeout overloaded " + SECRET  # never read
    return e


KIND_CASES = [
    ("timeout", lambda: LLMTimeout(SECRET), UPSTREAM, T),
    ("rate_limited", lambda: LLMRateLimited(SECRET), UPSTREAM, T),
    *[(f"llm_{n}", (lambda n=n: _llm(n)), UPSTREAM, T) for n in (408, 429, 500, 502, 503, 504, 529)],
    ("llm_conn", lambda: _llm(None, "APIConnectionError", LLMError), UPSTREAM, T),
    ("llm_timeout_type", lambda: _llm(None, "Timeout", LLMError), UPSTREAM, T),
    *[(f"llm_{n}", (lambda n=n: _llm(n)), INT, P) for n in (400, 401, 403, 404)],
    ("credits", lambda: LLMCreditsExhausted(SECRET), CREDITS, P),
    ("all_runs_credits_cause",
     lambda: _chained(AllRunsFailed(SECRET), LLMCreditsExhausted(SECRET)), CREDITS, P),
    ("bad_output", lambda: LLMBadOutput(SECRET), INT, P),
    ("output_invalid", lambda: _output_invalid(), "output_invalid", P),
    ("google_transient", lambda: ServiceUnavailable(SECRET), UPSTREAM, T),
    ("google_429", lambda: TooManyRequests(SECRET), UPSTREAM, T),
    ("google_perm_denied", lambda: PermissionDenied(SECRET), INT, P),
    ("google_unauth", lambda: Unauthenticated(SECRET), INT, P),
    ("google_not_found", lambda: NotFound(SECRET), INT, P),
    ("google_precondition", lambda: FailedPrecondition(SECRET), INT, P),
    ("timeout_builtin", lambda: TimeoutError(SECRET), DEADLINE, T),
    ("adapter_upstream", lambda: AdapterError(ErrorCode.UPSTREAM_UNAVAILABLE), UPSTREAM, T),
    ("adapter_deadline", lambda: AdapterError(ErrorCode.DEADLINE_EXCEEDED), DEADLINE, T),
    ("adapter_rate", lambda: AdapterError(ErrorCode.RATE_LIMITED), "rate_limited", T),
    ("adapter_unknown", lambda: AdapterError(AdapterCode.AUTH_LINKS_FAILED), INT, P),
    ("unknown", lambda: ValueError(SECRET), INT, P),
    ("all_runs_perm_cause", lambda: _chained(AllRunsFailed(SECRET), _llm(404)), INT, P),
    ("all_runs_transient_cause", lambda: _chained(AllRunsFailed(SECRET), _llm(503)), UPSTREAM, T),
    ("all_runs_no_cause", lambda: AllRunsFailed(SECRET), INT, P),
    ("step_failed", lambda: StepFailed(SECRET), INT, P),
    ("span", lambda: InvalidCodedSpan(SECRET), "invalid_coded_span", U),
    ("too_long", lambda: SessionTooLong(SECRET), "session_too_long", U),
    ("no_speech", lambda: AdapterError(ErrorCode.NO_SPEECH), "no_speech", U),
    ("not_separated", lambda: AdapterError(ErrorCode.SPEAKERS_NOT_SEPARATED), "speakers_not_separated", U),
    ("adapter_transcription", lambda: AdapterError(ErrorCode.TRANSCRIPTION_FAILED), TRANSCRIBE, P),
]  # fmt: skip


def _output_invalid():
    from onolys_engine import OutputInvalid

    return OutputInvalid(1, [])


@pytest.mark.parametrize("stage", ["validate", "stt", "run"])
@pytest.mark.parametrize(
    "make,code,kind", [c[1:] for c in KIND_CASES], ids=[c[0] for c in KIND_CASES]
)
def test_classify_table(make, code, kind, stage):
    f = classify(make(), stage)
    assert (f.code.code, f.kind) == (code, kind)
    assert f.code.category == kind


@pytest.mark.parametrize("stage", ["validate", "stt", "run"])
def test_classify_never_reads_provider_error_text(stage):
    assert classify(_llm(404), stage).kind == P  # provider_error says "503 timeout"


@pytest.mark.parametrize("stage", ["validate", "run"])
def test_input_error_outside_stt_is_the_users_invalid_parameters(stage):
    assert _wire(classify(InputError(SECRET), stage)) == ("invalid_parameters", U)


def test_stt_stage_input_error_is_our_config_bug():
    # unknown provider, no Google project, bad handle, no fixture: not the user's input
    assert _wire(classify(InputError(SECRET), "stt")) == (INT, P)
    assert _wire(classify(UnknownInputError(SECRET), "stt")) == (INT, P)


def test_stt_stage_kinds():
    assert _wire(classify(SttProviderError(SECRET), "stt")) == ("transcription_failed", P)
    assert _wire(classify(InvalidArgument(SECRET), "stt")) == ("transcription_failed", P)
    assert _wire(classify(ServiceUnavailable(SECRET), "stt")) == (UPSTREAM, T)
    assert _wire(classify(_transient_provider_error(), "stt")) == (UPSTREAM, T)


def test_repeated_transient_stt_stays_upstream_unavailable():
    # classify has no attempt: a repeat failure is classified exactly like the first
    assert _wire(to_public(ServiceUnavailable(SECRET), "stt")) == (UPSTREAM, True)
    assert _wire(classify(ServiceUnavailable(SECRET), "stt")) == (UPSTREAM, T)
    assert _wire(classify(_transient_provider_error(), "stt")) == (UPSTREAM, T)
    assert _wire(classify(SttProviderError(SECRET), "stt")) == ("transcription_failed", P)


def test_input_error_is_the_users_in_run_and_validate_but_ours_in_stt():
    assert _wire(classify(InputError(SECRET), "run")) == ("invalid_parameters", U)
    assert _wire(classify(InputError(SECRET), "validate")) == ("invalid_parameters", U)
    assert _wire(classify(InputError(SECRET), "stt")) == (INT, P)
    assert _wire(to_public(InputError(SECRET), "stt")) == (INT, False)


def test_every_session_state_is_a_valid_status_state():
    """StatusState derives from SessionState: a new session state must validate in status docs."""
    from typing import get_args

    from onolys_api.utils.constants import SessionState, StatusState

    assert set(get_args(SessionState)) | {"upload_failed"} == set(get_args(StatusState))


def test_credits_exhausted_kind_is_permanent_and_has_fixed_message():
    assert ErrorCode(CREDITS).category == P
    assert CREDITS in ERROR_CODES and SECRET not in ErrorCode(CREDITS).message
