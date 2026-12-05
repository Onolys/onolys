"""Month charge/refund helpers: the pure refund rule and the in-transaction charge/refund.

Db-level tests run against the isolated local Firestore emulator.
"""

import uuid

import pytest
from pipeline.test_first_run import new_session, repo  # noqa: F401  (fixture)

from onolys_api.external.firestore.store import in_transaction
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.models import SessionError
from onolys_api.tasks.errors import KIND_BY_CODE, Failure
from onolys_api.usage import docs as usage_docs
from onolys_api.usage.charge import (
    charge_in_transaction,
    read_charge_usage,
    refund_applies,
    refund_in_transaction,
)
from onolys_api.usage.limits import LimitDefaults
from onolys_api.utils import paths
from onolys_api.utils.errors import ApiError

pytestmark = pytest.mark.unit
DEFAULTS = LimitDefaults(eval_day=99, interview_day=99, eval_month=10, interview_month=5)


@pytest.mark.parametrize(
    ("code", "kind", "expected"),
    [
        ("upstream_unavailable", "transient", True),
        ("deadline_exceeded", "transient", True),
        ("internal_error", "permanent_internal", True),
        ("output_invalid", "permanent_internal", True),
        ("transcription_failed", "permanent_internal", True),
        ("speakers_not_separated", "user_file", True),
        ("some_future_code", "permanent_internal", True),
        ("no_speech", "user_file", False),
        ("invalid_coded_span", "user_file", False),
        ("session_too_long", "user_file", False),
        ("invalid_parameters", "user_file", False),
    ],
)
def test_refund_applies_table(code, kind, expected):
    assert refund_applies(Failure(code, kind)) is expected


def test_refund_applies_derives_kind_from_code_when_missing():
    assert refund_applies(SessionError(code="no_speech")) is False
    assert refund_applies(SessionError(code="speakers_not_separated")) is True
    assert refund_applies(SessionError(code="never_heard_of_it")) is True  # unknown: refund


def test_transcription_failed_is_stored_as_permanent_internal():
    assert KIND_BY_CODE["transcription_failed"] == "permanent_internal"


def _charge(repo, uid, sid, month, units=1):  # noqa: F811
    ref = repo.client.document(paths.session(sid))
    user_ref = repo.client.document(paths.document("users", uid))

    def fn(txn):
        sess = ref.get(transaction=txn).to_dict() or {}
        user = user_ref.get(transaction=txn).to_dict() or {}
        usage_ref, usage = read_charge_usage(repo, txn, uid, month)
        return charge_in_transaction(
            txn, ref, sess, usage_ref, usage, user, uid, month, units, DEFAULTS
        )

    return in_transaction(repo, fn)


def _refund(repo, uid, sid):  # noqa: F811
    ref = repo.client.document(paths.session(sid))

    def fn(txn):
        sess = ref.get(transaction=txn).to_dict() or {}
        usage_ref, usage = read_charge_usage(repo, txn, uid, (sess.get("charge") or {}).get("month"))
        return refund_in_transaction(txn, ref, sess, usage_ref, usage)

    return in_transaction(repo, fn)


def _runs(repo, uid, month):  # noqa: F811
    return usage_docs.get_usage_month(repo, uid, month).runs


def test_charge_holds_units_and_is_idempotent(repo):  # noqa: F811
    uid, month = "uc" + uuid.uuid4().hex[:6], "2026-11"
    sid = new_session(repo, uid, state="uploading")
    assert _charge(repo, uid, sid, month, 2) is True
    assert _charge(repo, uid, sid, month, 2) is False  # repeat complete: no second charge
    sess = sessions_docs.get_session(repo, uid, sid)
    assert (sess.charge.month, sess.charge.units, sess.charge.state) == (month, 2, "held")
    assert _runs(repo, uid, month) == 2


def test_charge_over_cap_raises_monthly_cap_reached_and_writes_nothing(repo):  # noqa: F811
    uid, month = "uc" + uuid.uuid4().hex[:6], "2026-11"
    first = new_session(repo, uid, state="uploading")
    _charge(repo, uid, first, month, 9)
    sid = new_session(repo, uid, state="uploading")
    with pytest.raises(ApiError) as exc:
        _charge(repo, uid, sid, month, 2)
    assert exc.value.status == 429
    assert exc.value.details == [
        {"code": "monthly_cap_reached", "message": exc.value.message, "period": "month"}
    ]
    assert _runs(repo, uid, month) == 9
    assert sessions_docs.get_session(repo, uid, sid).charge is None


def test_interview_linked_session_is_never_charged(repo):  # noqa: F811
    uid, month = "uc" + uuid.uuid4().hex[:6], "2026-11"
    sid = new_session(repo, uid, state="uploading", interview_id="iv1")
    assert _charge(repo, uid, sid, month) is False
    assert _runs(repo, uid, month) == 0
    assert sessions_docs.get_session(repo, uid, sid).charge is None


def test_refund_twice_decrements_once(repo):  # noqa: F811
    uid, month = "uc" + uuid.uuid4().hex[:6], "2026-11"
    sid = new_session(repo, uid, state="uploading")
    _charge(repo, uid, sid, month, 3)
    assert _refund(repo, uid, sid) is True
    assert _refund(repo, uid, sid) is False
    assert _runs(repo, uid, month) == 0
    assert sessions_docs.get_session(repo, uid, sid).charge.state == "refunded"


def test_refund_without_charge_changes_nothing(repo):  # noqa: F811
    uid = "uc" + uuid.uuid4().hex[:6]
    sid = new_session(repo, uid, state="uploading")
    assert _refund(repo, uid, sid) is False


def test_refunded_session_can_be_charged_again(repo):  # noqa: F811
    uid, month = "uc" + uuid.uuid4().hex[:6], "2026-11"
    sid = new_session(repo, uid, state="uploading")
    _charge(repo, uid, sid, month)
    _refund(repo, uid, sid)
    assert _charge(repo, uid, sid, month) is True
    assert _runs(repo, uid, month) == 1


def test_november_charge_refunded_in_december_decrements_november(repo):  # noqa: F811
    uid = "uc" + uuid.uuid4().hex[:6]
    sid = new_session(repo, uid, state="uploading")
    _charge(repo, uid, sid, "2026-11")
    other = new_session(repo, uid, state="uploading")
    _charge(repo, uid, other, "2026-12")
    _refund(repo, uid, sid)
    assert _runs(repo, uid, "2026-11") == 0
    assert _runs(repo, uid, "2026-12") == 1
