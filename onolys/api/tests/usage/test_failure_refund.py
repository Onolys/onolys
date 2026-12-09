"""The refund hook of the failure writers (`transition_session`/`advance`, `fail_run_attempt`,
`fail_stale_session`).

A refund decrements the session's `charge.month` usage once, inside the transaction that writes
`failed`; a second invocation changes nothing. Db-level tests run against the Firestore emulator.
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from helpers.document_builders import create_running_run
from pipeline.test_first_run import (
    RecordingQueue,
    mk_settings,
    new_session,
    repo,  # noqa: F401  (fixture)
    set_flags,
    units_used,
)

from onolys_api.external.firestore.store import NotFoundError, in_transaction
from onolys_api.pipeline.run import fail_run_attempt
from onolys_api.pipeline.start import maybe_start_first_run
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.deletion import delete_session_data, discard_failed_upload
from onolys_api.sessions.lifecycle import cancel_session
from onolys_api.sessions.models import SessionError
from onolys_api.sessions.state import advance
from onolys_api.sessions.sweep import fail_stale_session
from onolys_api.tasks.errors import Superseded
from onolys_api.tasks.runner import RunAttempt
from onolys_api.usage import limits as caps
from onolys_api.usage.allowance import Usage
from onolys_api.usage.limits import LimitDefaults
from onolys_api.utils import paths
from onolys_api.utils.constants import SESSION_FAILED
from onolys_api.utils.error_codes import ErrorCode

pytestmark = pytest.mark.unit
DEFAULTS = LimitDefaults(eval_month=10, interview_month=5)
READY = {"transcript_ready": True, "speaker_confirmed": True, "clinician_speaker": "S1"}


def _uid() -> str:
    return "rf" + uuid.uuid4().hex[:8]


def _charged(repo, uid, state, **fields):  # noqa: F811
    """A session in `state` holding a charge of one unit on the current month."""
    sid = new_session(repo, uid, state=state, **fields)
    ref = repo.client.document(paths.session(sid))

    def fn(txn):
        sess = ref.get(transaction=txn).to_dict() or {}
        return Usage.session(repo, txn, uid, ref, sess).charge(1, defaults=DEFAULTS)

    assert in_transaction(repo, fn) is True
    return sid


def _used(repo, uid) -> int:  # noqa: F811
    return units_used(repo, uid)


def _charge_state(repo, uid, sid):  # noqa: F811
    return sessions_docs.get_session(repo, uid, sid).charge.state


def _fail(repo, uid, sid, code, step):  # noqa: F811
    advance(repo, uid, sid, to=SESSION_FAILED, step=step, error=SessionError(code=code, step=step))


@pytest.mark.parametrize(
    ("state", "step", "code"),
    [
        ("validating", "validate", "internal_error"),  # system failure at validate
        ("transcribing", "transcribe", "upstream_unavailable"),  # system failure at transcribe
        ("transcribing", "transcribe", "transcription_failed"),  # reclassified: refunds
        ("transcribing", "transcribe", "speakers_not_separated"),  # the one user_file refund
        ("transcribing", "transcribe", "output_invalid"),  # generic permanent code
        ("transcribing", "transcribe", "session_too_long"),  # user_file, now refunds
        ("transcribing", "transcribe", "invalid_coded_span"),  # user_file, now refunds
        ("transcribing", "transcribe", "invalid_parameters"),  # user_file, now refunds
    ],
)
def test_failure_writer_refunds_once(repo, state, step, code):  # noqa: F811
    uid = _uid()
    sid = _charged(repo, uid, state)
    assert _used(repo, uid) == 1
    _fail(repo, uid, sid, code, step)
    assert _used(repo, uid) == 0
    sess = sessions_docs.get_session(repo, uid, sid)
    assert sess.charge.state == "refunded" and sess.error.counted is False
    assert sessions_docs.get_status(repo, uid, sid).counted is False
    # a second failing write (redelivery, race) refunds nothing more
    try:
        _fail(repo, uid, sid, code, step)
    except Exception as e:  # failed -> failed may be refused as an invalid state
        assert not isinstance(e, AssertionError), e
    assert _used(repo, uid) == 0 and _charge_state(repo, uid, sid) == "refunded"


def test_no_speech_keeps_the_unit(repo):  # noqa: F811
    uid = _uid()
    sid = _charged(repo, uid, "transcribing")
    _fail(repo, uid, sid, "no_speech", "transcribe")
    assert _used(repo, uid) == 1
    sess = sessions_docs.get_session(repo, uid, sid)
    assert sess.charge.state == "held" and sess.error.counted is True


def test_unknown_code_keeps_the_unit(repo):  # noqa: F811
    uid = _uid()
    sid = _charged(repo, uid, "transcribing")
    _fail(repo, uid, sid, "never_heard_of_it", "transcribe")
    assert _used(repo, uid) == 1
    sess = sessions_docs.get_session(repo, uid, sid)
    assert sess.charge.state == "held" and sess.error.counted is True


def test_fail_run_attempt_refunds_once(repo):  # noqa: F811
    uid = _uid()
    sid = _charged(repo, uid, "running")
    create_running_run(repo, uid, sid, "r1")
    attempt = RunAttempt(repo, uid, sid, "r1", 1)
    now = datetime.now(UTC)
    fail_run_attempt(attempt, "run", ErrorCode.INTERNAL_ERROR, now, None)
    assert _used(repo, uid) == 0 and _charge_state(repo, uid, sid) == "refunded"
    with pytest.raises(Superseded):  # the run is no longer active: the second call is refused
        fail_run_attempt(attempt, "run", ErrorCode.INTERNAL_ERROR, now, None)
    assert _used(repo, uid) == 0


def test_fail_run_attempt_with_user_file_error_keeps_the_unit(repo):  # noqa: F811
    uid = _uid()
    sid = _charged(repo, uid, "running")
    create_running_run(repo, uid, sid, "r1")
    fail_run_attempt(
        RunAttempt(repo, uid, sid, "r1", 1), "run", ErrorCode.NO_SPEECH, datetime.now(UTC), None
    )
    assert _used(repo, uid) == 1 and _charge_state(repo, uid, sid) == "held"


def test_run_enqueue_failure_refunds_once(repo):  # noqa: F811
    uid = _uid()
    sid = _charged(repo, uid, "awaiting_input", ready=True, **READY)
    set_flags(repo, uid, sid, rating_submitted=True)
    maybe_start_first_run(repo, RecordingQueue(fail=True), uid, sid, mk_settings())
    sess = sessions_docs.get_session(repo, uid, sid)
    assert sess.state == "failed" and sess.error.code == "upstream_unavailable"
    assert units_used(repo, uid) == 0  # unit refunded
    assert _charge_state(repo, uid, sid) == "refunded"
    # a repeat of the failure write changes nothing
    try:
        _fail(repo, uid, sid, "upstream_unavailable", None)
    except Exception as e:
        assert not isinstance(e, AssertionError), e
    assert units_used(repo, uid) == 0


def test_stale_sweep_refunds_once(repo):  # noqa: F811
    uid = _uid()
    sid = _charged(repo, uid, "transcribing")
    before = datetime.now(UTC) + timedelta(hours=1)
    err = SessionError(code="deadline_exceeded", step="transcribe")
    assert fail_stale_session(repo, uid, sid, "transcribing", before, err, fail_runs=True)
    assert _used(repo, uid) == 0 and _charge_state(repo, uid, sid) == "refunded"
    assert not fail_stale_session(repo, uid, sid, "transcribing", before, err, fail_runs=True)
    assert _used(repo, uid) == 0


def test_stale_sweep_keeps_the_unit_when_a_run_is_done(repo):  # noqa: F811
    from onolys_api.runs import docs as run_docs

    uid = _uid()
    sid = _charged(repo, uid, "running")
    create_running_run(repo, uid, sid, "r1")
    run_docs.update_run(repo, uid, sid, "r1", {"status": "done"})
    before = datetime.now(UTC) + timedelta(hours=1)
    err = SessionError(code="deadline_exceeded", step="run")
    assert fail_stale_session(repo, uid, sid, "running", before, err, fail_runs=True)
    assert _used(repo, uid) == 1 and _charge_state(repo, uid, sid) == "held"


@pytest.mark.parametrize("state", ["validating", "running"])
def test_cancel_never_refunds(repo, state):  # noqa: F811
    uid = _uid()
    sid = _charged(repo, uid, state)
    if state == "running":
        create_running_run(repo, uid, sid, "r1")
    out = cancel_session(repo, uid, sid)
    assert out == ("cancelled", True)
    assert _used(repo, uid) == 1 and _charge_state(repo, uid, sid) == "held"
    assert cancel_session(repo, uid, sid) == ("cancelled", True)
    assert _used(repo, uid) == 1


def test_delete_after_submit_never_refunds(repo):  # noqa: F811
    uid = _uid()
    sid = _charged(repo, uid, "running")
    create_running_run(repo, uid, sid, "r1")
    assert delete_session_data(repo, repo.blobs, uid, sid)
    assert _used(repo, uid) == 1


@pytest.mark.parametrize(
    "code", ["audio_unreadable", "unsupported_audio", "audio_too_large", "audio_too_long"]
)
def test_discard_failed_upload_refunds_once(repo, code):  # noqa: F811
    uid = _uid()
    sid = _charged(repo, uid, "validating")
    assert _used(repo, uid) == 1
    discard_failed_upload(repo, uid, sid, code)
    assert _used(repo, uid) == 0
    with pytest.raises(NotFoundError):  # redelivery after cleanup: no session left to act on
        discard_failed_upload(repo, uid, sid, code)
    # redelivery onto our own tombstone returns early, even with a charge still marked held
    repo.client.document(paths.session(sid)).set(
        {"uid": uid, "state": "deleting", "discard_code": code,
         "charge": {"month": caps.utc_month(), "units": 1, "state": "held"}}
    )  # fmt: skip
    discard_failed_upload(repo, uid, sid, code)
    assert _used(repo, uid) == 0


def test_discard_failed_upload_interview_linked_refunds_nothing(repo):  # noqa: F811
    uid = _uid()
    _charged(repo, uid, "validating")  # another session holds the month's one unit
    linked = new_session(repo, uid, state="validating", interview_id="iv-none")
    discard_failed_upload(repo, uid, linked, "audio_too_long")
    assert _used(repo, uid) == 1  # a linked session was never charged, so nothing is refunded


def test_validate_docstring_no_longer_says_nothing_counted():
    from onolys_api.audio import validate

    assert "Nothing was counted" not in validate.__doc__
    assert "refunded in the same transaction" in validate.__doc__
