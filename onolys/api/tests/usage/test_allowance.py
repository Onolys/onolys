"""`Usage` (session and interview), `charge_counted`, `refund_applies`, `interview_refundable`.

The pure tests need no database. Db-level tests run against the isolated local Firestore emulator.
"""

import logging
import uuid
from datetime import UTC, datetime, timedelta
from functools import partial
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from google.api_core.exceptions import Aborted, RetryError
from google.api_core.retry import Retry
from google.auth.credentials import AnonymousCredentials
from google.cloud import firestore
from google.cloud.firestore_v1.document import DocumentReference
from pipeline.test_first_run import repo  # noqa: F401  (fixture)

from onolys_api.external.firestore import store
from onolys_api.external.firestore.store import Db, in_transaction
from onolys_api.sessions.deletion import discard_failed_upload
from onolys_api.sessions.lifecycle import transition_session
from onolys_api.sessions.models import SessionError
from onolys_api.sessions.state import transition_plan
from onolys_api.usage import docs as usage_docs
from onolys_api.usage import limits as caps
from onolys_api.usage.allowance import (
    Usage,
    charge_counted,
    interview_refundable,
    log_refund,
    refund_applies,
)
from onolys_api.usage.limits import LimitDefaults
from onolys_api.utils import log, paths
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.errors import ApiError
from onolys_api.voice import service as voice_service
from onolys_api.voice.docs import InterviewDoc

pytestmark = pytest.mark.unit
DEFAULTS = LimitDefaults(eval_month=10, interview_month=5)
PRIOR = "2026-01"
HELD = {"month": PRIOR, "units": 1, "state": "held"}


def _uid() -> str:
    return "ua" + uuid.uuid4().hex[:8]


# --- Pure: rules and no-op paths touch nothing.


@pytest.mark.parametrize(
    ("charge", "expected"),
    [
        ({"month": "2026-11", "units": 2, "state": "held"}, True),
        ({"state": "refunded"}, False),
        ({}, False),
        (None, False),
    ],
)
def test_charge_counted_is_true_only_for_a_held_charge(charge, expected):
    assert charge_counted(charge) is expected


@pytest.mark.parametrize(
    ("code", "kind", "expected"),
    [
        ("upstream_unavailable", "transient", True),
        ("deadline_exceeded", "transient", True),
        ("internal_error", "permanent_internal", True),
        ("transcription_failed", "permanent_internal", True),
        ("speakers_not_separated", "user_file", True),
        ("no_speech", "user_file", False),  # the only registry code that keeps the unit
        ("invalid_coded_span", "user_file", True),
        ("session_too_long", "user_file", True),
        ("invalid_parameters", "user_file", True),
        # a code outside the registry keeps the unit, whatever its stored kind
        ("some_future_code", "permanent_internal", False),
        ("some_future_code", "transient", False),
        ("some_future_code", "user_file", False),
    ],
)
def test_refund_applies_table(code, kind, expected):
    assert refund_applies(SessionError(code=code, kind=kind)) is expected


def test_refund_applies_derives_kind_from_code_when_missing():
    assert refund_applies(SessionError(code="no_speech")) is False
    assert refund_applies(SessionError(code="speakers_not_separated")) is True
    assert refund_applies(SessionError(code="never_heard_of_it")) is False  # unknown: kept
    assert refund_applies(SimpleNamespace(code=None)) is False  # missing: kept


NOW = datetime(2026, 11, 21, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ({}, True),  # never live: 0 s
        ({"duration_s": 5.0, "disconnected_at": NOW}, True),
        ({"duration_s": 60.0, "disconnected_at": NOW}, False),
        # still connected: the last checkpoint is aged, a stale duration cannot dodge the charge
        ({"duration_s": 5.0, "seen_at": NOW - timedelta(seconds=120)}, False),
        ({"duration_s": 5.0, "seen_at": NOW - timedelta(seconds=2)}, True),
    ],
)
def test_interview_refundable(data, expected):
    assert interview_refundable(data, NOW, 30.0) is expected


def _untouched():
    return MagicMock(name="db"), MagicMock(name="txn"), MagicMock(name="ref")


def _assert_no_io(db, txn, ref):
    assert db.mock_calls == [] and txn.mock_calls == [] and ref.mock_calls == []


def test_construction_reads_nothing():
    db, txn, ref = _untouched()
    Usage.session(db, txn, "u1", ref, {"charge": HELD})
    Usage.interview(db, txn, "u1", ref, {"reservation_month": PRIOR})
    _assert_no_io(db, txn, ref)


def test_session_charge_noop_when_a_charge_is_held():
    db, txn, ref = _untouched()
    doc = {"charge": dict(HELD)}
    unit = Usage.session(db, txn, "u1", ref, doc)
    assert unit.charge(3, defaults=DEFAULTS) is False  # no top-up
    assert unit.counted is True
    assert doc["charge"] == HELD
    _assert_no_io(db, txn, ref)


def test_session_charge_noop_when_linked_to_an_interview():
    db, txn, ref = _untouched()
    doc = {"interview_id": "iv1"}
    unit = Usage.session(db, txn, "u1", ref, doc)
    assert unit.charge(defaults=DEFAULTS) is False
    assert unit.counted is False
    assert "charge" not in doc
    _assert_no_io(db, txn, ref)


@pytest.mark.parametrize(
    ("doc", "error", "refundable"),
    [
        ({}, None, True),  # no charge
        ({"charge": {"state": "refunded"}}, None, True),  # already refunded
        ({"charge": dict(HELD)}, None, False),  # report already delivered
        ({"charge": dict(HELD)}, SessionError(code="no_speech"), True),  # user's fault: kept
    ],
)
def test_session_refund_false_reads_and_writes_nothing(doc, error, refundable):
    db, txn, ref = _untouched()
    before = dict(doc.get("charge") or {})
    usage = Usage.session(db, txn, "u1", ref, doc)
    assert usage.refund(error, refundable=refundable) is False
    assert (doc.get("charge") or {}) == before
    _assert_no_io(db, txn, ref)


def test_no_speech_failure_keeps_the_unit_counted():
    db, txn, ref = _untouched()
    usage = Usage.session(db, txn, "u1", ref, {"charge": dict(HELD)})
    assert usage.refund(SessionError(code="no_speech")) is False
    assert usage.counted is True


def test_interview_refund_false_when_already_refunded_or_not_refundable():
    db, txn, ref = _untouched()
    done = Usage.interview(db, txn, "u1", ref, {"reservation_month": PRIOR, "refunded": True})
    assert done.refund() is False
    assert done.counted is False
    live = Usage.interview(db, txn, "u1", ref, {"reservation_month": PRIOR})
    assert live.refund(refundable=False) is False
    assert live.counted is True
    _assert_no_io(db, txn, ref)


# --- Emulator: session charge and refund.


def _session(repo, uid, **fields):  # noqa: F811
    """A bare session doc; returns its id."""
    sid = uuid.uuid4().hex
    repo.client.document(paths.session(sid)).set({"uid": uid, **fields})
    return sid


def _usage(repo, uid, month, **fields):  # noqa: F811
    repo.client.document(paths.usage_month(uid, month)).set({"uid": uid, "month": month, **fields})


def _runs(repo, uid, month):  # noqa: F811
    return usage_docs.get_usage_month(repo, uid, month).runs


def _session_step(repo, uid, sid, action):  # noqa: F811
    """Run `action(usage)` on a freshly read session doc in one transaction; returns
    `(result, counted)`."""
    ref = repo.client.document(paths.session(sid))

    def fn(txn):
        doc = ref.get(transaction=txn).to_dict() or {}
        usage = Usage.session(repo, txn, uid, ref, doc)
        return action(usage), usage.counted

    return in_transaction(repo, fn)


def _stored_charge(repo, sid):  # noqa: F811
    return (repo.client.document(paths.session(sid)).get().to_dict() or {}).get("charge")


def test_session_charge_takes_units_on_the_current_month(repo):  # noqa: F811
    uid, month = _uid(), caps.utc_month()
    sid = _session(repo, uid)
    assert _session_step(repo, uid, sid, lambda u: u.charge(2, defaults=DEFAULTS)) == (True, True)
    assert _stored_charge(repo, sid) == {"month": month, "units": 2, "state": "held"}
    doc = usage_docs.get_usage_month(repo, uid, month)
    assert (doc.uid, doc.month, doc.runs) == (uid, month, 2)  # missing usage doc was created


def test_session_charge_twice_is_a_noop_without_top_up(repo):  # noqa: F811
    uid, month = _uid(), caps.utc_month()
    sid = _session(repo, uid)
    _session_step(repo, uid, sid, lambda u: u.charge(1, defaults=DEFAULTS))
    assert _session_step(repo, uid, sid, lambda u: u.charge(3, defaults=DEFAULTS)) == (False, True)
    assert _stored_charge(repo, sid) == {"month": month, "units": 1, "state": "held"}
    assert _runs(repo, uid, month) == 1


def test_session_charge_over_cap_raises_429_and_writes_nothing(repo):  # noqa: F811
    uid, month = _uid(), caps.utc_month()
    _usage(repo, uid, month, runs=9)
    sid = _session(repo, uid)
    with pytest.raises(ApiError) as exc:
        _session_step(repo, uid, sid, lambda u: u.charge(2, defaults=DEFAULTS))
    assert exc.value.status == 429
    assert exc.value.details == [
        {"code": "monthly_cap_reached", "message": exc.value.message, "period": "month"}
    ]
    assert _runs(repo, uid, month) == 9
    assert _stored_charge(repo, sid) is None


def test_session_charge_honours_the_user_override(repo):  # noqa: F811
    uid, month = _uid(), caps.utc_month()
    repo.client.document(paths.document("users", uid)).set({"limits": {"eval": {"month": 1}}})
    first, second = _session(repo, uid), _session(repo, uid)
    assert _session_step(repo, uid, first, lambda u: u.charge(defaults=DEFAULTS))[0] is True
    with pytest.raises(ApiError):
        _session_step(repo, uid, second, lambda u: u.charge(defaults=DEFAULTS))
    assert _runs(repo, uid, month) == 1


def test_session_charge_noop_for_interview_linked_session(repo):  # noqa: F811
    uid, month = _uid(), caps.utc_month()
    sid = _session(repo, uid, interview_id="iv1")
    assert _session_step(repo, uid, sid, lambda u: u.charge(defaults=DEFAULTS)) == (False, False)
    assert _stored_charge(repo, sid) is None
    assert _runs(repo, uid, month) == 0


def test_session_refund_true_once_then_false(repo):  # noqa: F811
    uid, month = _uid(), caps.utc_month()
    sid = _session(repo, uid)
    _session_step(repo, uid, sid, lambda u: u.charge(3, defaults=DEFAULTS))
    assert _session_step(repo, uid, sid, lambda u: u.refund()) == (True, False)
    assert _session_step(repo, uid, sid, lambda u: u.refund()) == (False, False)
    assert _stored_charge(repo, sid)["state"] == "refunded"
    assert _runs(repo, uid, month) == 0


def test_session_refund_follows_the_error_category(repo):  # noqa: F811
    uid, month = _uid(), caps.utc_month()
    cases = [
        (SessionError(code="no_speech"), False),
        (SessionError(code="speakers_not_separated"), True),
        (SessionError(code="never_heard_of_it"), False),  # unknown code: unit kept
        (SessionError(code="internal_error"), True),
        (None, True),  # error=None always refunds
    ]
    for error, refunded in cases:
        sid = _session(repo, uid)
        _session_step(repo, uid, sid, lambda u: u.charge(defaults=LimitDefaults(99, 99)))
        before = _runs(repo, uid, month)
        got = _session_step(repo, uid, sid, lambda u, e=error: u.refund(e))
        assert got == (refunded, not refunded), error
        assert _runs(repo, uid, month) == before - (1 if refunded else 0)


def test_session_refund_not_refundable_keeps_the_unit(repo):  # noqa: F811
    uid, month = _uid(), caps.utc_month()
    sid = _session(repo, uid)
    _session_step(repo, uid, sid, lambda u: u.charge(defaults=DEFAULTS))
    got = _session_step(repo, uid, sid, lambda u: u.refund(refundable=False))
    assert got == (False, True)
    assert _runs(repo, uid, month) == 1
    assert _stored_charge(repo, sid)["state"] == "held"


def test_session_refund_lands_on_the_charge_month_not_the_current_one(repo):  # noqa: F811
    uid, current = _uid(), caps.utc_month()
    _usage(repo, uid, PRIOR, runs=3)
    _usage(repo, uid, current, runs=4)
    sid = _session(repo, uid, charge=dict(HELD))
    assert _session_step(repo, uid, sid, lambda u: u.refund(None)) == (True, False)
    assert _runs(repo, uid, PRIOR) == 2
    assert _runs(repo, uid, current) == 4


def test_session_refund_clamps_at_zero_and_creates_a_missing_usage_doc(repo):  # noqa: F811
    uid = _uid()
    sid = _session(repo, uid, charge={"month": PRIOR, "units": 5, "state": "held"})
    assert _session_step(repo, uid, sid, lambda u: u.refund()) == (True, False)
    doc = usage_docs.get_usage_month(repo, uid, PRIOR)
    assert (doc.uid, doc.month, doc.runs) == (uid, PRIOR, 0)
    assert repo.client.document(paths.usage_month(uid, PRIOR)).get().exists


# --- Emulator: interviews.


def _interview(repo, uid, month="2026-11", **fields):  # noqa: F811
    iid = uuid.uuid4().hex
    repo.client.document(paths.document("interviews", iid)).set(
        {"uid": uid, "state": "created", "reservation_month": month, **fields}
    )
    return iid


def _interview_step(repo, uid, iid, action):  # noqa: F811
    ref = repo.client.document(paths.document("interviews", iid))

    def fn(txn):
        doc = ref.get(transaction=txn).to_dict() or {}
        usage = Usage.interview(repo, txn, uid, ref, doc)
        return action(usage), usage.counted

    return in_transaction(repo, fn)


def _interviews(repo, uid, month):  # noqa: F811
    return usage_docs.get_usage_month(repo, uid, month).interviews


def test_interview_charge_takes_a_unit_on_the_reservation_month(repo):  # noqa: F811
    uid = _uid()
    iid = _interview(repo, uid)
    assert _interview_step(repo, uid, iid, lambda u: u.charge(defaults=DEFAULTS)) == (True, True)
    doc = usage_docs.get_usage_month(repo, uid, "2026-11")
    assert (doc.uid, doc.month, doc.interviews) == (uid, "2026-11", 1)


def test_interview_charge_over_cap_raises_interview_cap_reached(repo):  # noqa: F811
    uid = _uid()
    _usage(repo, uid, "2026-11", interviews=5)
    iid = _interview(repo, uid)
    with pytest.raises(ApiError) as exc:
        _interview_step(repo, uid, iid, lambda u: u.charge(defaults=DEFAULTS))
    assert exc.value.status == 429
    assert exc.value.details == [
        {"code": "interview_cap_reached", "message": exc.value.message, "period": "month"}
    ]
    assert _interviews(repo, uid, "2026-11") == 5


def test_interview_refund_once_on_the_reservation_month(repo):  # noqa: F811
    uid = _uid()
    _usage(repo, uid, "2026-11", interviews=3)
    iid = _interview(repo, uid)
    assert _interview_step(repo, uid, iid, lambda u: (u.refund(), u.refund())) == (
        (True, False), False,
    )  # the second call, on the in-memory doc, is a no-op
    assert _interviews(repo, uid, "2026-11") == 2
    assert _interviews(repo, uid, caps.utc_month()) == 0
    stored = repo.client.document(paths.document("interviews", iid)).get().to_dict()
    assert "refunded" not in stored  # the caller stores the doc with its own write


def test_interview_refund_not_refundable_changes_nothing(repo):  # noqa: F811
    uid = _uid()
    _usage(repo, uid, "2026-11", interviews=3)
    iid = _interview(repo, uid)
    assert _interview_step(repo, uid, iid, lambda u: u.refund(refundable=False)) == (False, True)
    assert _interviews(repo, uid, "2026-11") == 3


def test_interview_refund_creates_a_missing_usage_doc_and_clamps_at_zero(repo):  # noqa: F811
    uid = _uid()
    iid = _interview(repo, uid)
    assert _interview_step(repo, uid, iid, lambda u: u.refund()) == (True, False)
    doc = usage_docs.get_usage_month(repo, uid, "2026-11")
    assert (doc.uid, doc.month, doc.interviews) == (uid, "2026-11", 0)
    assert repo.client.document(paths.usage_month(uid, "2026-11")).get().exists


# --- The `usage_refund` event: one per actual refund, none otherwise (no database needed).


def _mock_usage(kind, doc, ref_id):
    db = MagicMock()
    db.client.document.return_value.get.return_value.to_dict.return_value = {}
    ref = SimpleNamespace(id=ref_id)
    build = Usage.session if kind == "eval" else Usage.interview
    return build(db, MagicMock(), "uid1", ref, doc)


def _refund_events(caplog) -> list[dict]:
    return [r.fields for r in caplog.records if r.getMessage() == "usage_refund"]


def test_session_refund_logs_one_usage_refund_event(caplog):
    usage = _mock_usage("eval", {"charge": dict(HELD)}, "s1")
    with caplog.at_level(logging.INFO, logger="onolys_api.events"):
        assert usage.refund(SessionError(code="upstream_unavailable")) is True
        assert usage.refund(SessionError(code="upstream_unavailable")) is False  # already refunded
        log_refund(usage.refund_log)
    (event,) = _refund_events(caplog)
    assert event["kind"] == "session"
    assert event["session_id"] == "s1"
    assert event["error_code"] == "upstream_unavailable"
    assert event["reservation_month"] == PRIOR
    assert event["uid_hash"] == log.uid_hash("uid1")


def test_session_refund_without_error_logs_the_reason(caplog):
    usage = _mock_usage("eval", {"charge": dict(HELD)}, "s1")
    with caplog.at_level(logging.INFO, logger="onolys_api.events"):
        usage.refund(reason="audio_unreadable")
        log_refund(usage.refund_log)
    (event,) = _refund_events(caplog)
    assert event["reason"] == "audio_unreadable"
    assert "error_code" not in event


def test_interview_refund_logs_one_usage_refund_event(caplog):
    usage = _mock_usage("interview", {"reservation_month": "2026-11"}, "i1")
    with caplog.at_level(logging.INFO, logger="onolys_api.events"):
        assert usage.refund(reason="abandoned") is True
        assert usage.refund(reason="abandoned") is False
        log_refund(usage.refund_log)
    (event,) = _refund_events(caplog)
    assert event["kind"] == "interview"
    assert event["interview_id"] == "i1"
    assert event["reason"] == "abandoned"
    assert event["reservation_month"] == "2026-11"


@pytest.mark.parametrize(
    ("kind", "doc", "kwargs"),
    [
        ("eval", {"charge": dict(HELD)}, {"refundable": False}),
        ("eval", {"charge": dict(HELD)}, {"error": SessionError(code="no_speech")}),
        ("eval", {"charge": {"month": PRIOR, "state": "refunded"}}, {}),
        ("eval", {}, {}),
        ("interview", {"reservation_month": "2026-11"}, {"refundable": False}),
        ("interview", {"reservation_month": "2026-11", "refunded": True}, {}),
    ],
)
def test_no_refund_logs_no_event(caplog, kind, doc, kwargs):
    with caplog.at_level(logging.INFO, logger="onolys_api.events"):
        usage = _mock_usage(kind, doc, "x")
        assert usage.refund(**kwargs) is False
        log_refund(usage.refund_log)
    assert _refund_events(caplog) == []


@pytest.fixture
def usage_rpc(monkeypatch):
    client = firestore.Client(project="demo-usage-logging", credentials=AnonymousCredentials())
    rpc = MagicMock()
    rpc.begin_transaction.return_value.transaction = b"test-txn"
    monkeypatch.setattr(client, "_firestore_api_internal", rpc)
    monkeypatch.setattr(store, "Retry", partial(Retry, timeout=0))
    return Db(client, MagicMock()), rpc


@pytest.mark.parametrize("winning_attempt", ["refund", "already_discarded", "exhausted"])
def test_discard_logs_refund_only_from_committing_attempt(
    usage_rpc, monkeypatch, caplog, winning_attempt
):
    db, rpc = usage_rpc
    attempts = []

    def get(ref, *, transaction=None):
        data = {}
        exists = transaction is not None
        if ref.path == paths.session("s1") and exists:
            data = {"uid": "uid1", "state": "validating", "charge": dict(HELD)}
            if attempts and winning_attempt == "already_discarded":
                data = {"uid": "uid1", "state": "deleting", "discard_code": "audio_unreadable"}
        elif ref.path == paths.usage_month("uid1", PRIOR):
            data = {"runs": 2}
        else:
            exists = False
        return SimpleNamespace(exists=exists, to_dict=lambda: data)

    def commit(*, request, metadata):
        assert _refund_events(caplog) == []
        attempts.append(list(request["writes"]))
        if len(attempts) == 1 or winning_attempt == "exhausted":
            raise Aborted("test conflict")
        return SimpleNamespace(write_results=[], commit_time=None)

    monkeypatch.setattr(DocumentReference, "get", get)
    rpc.commit.side_effect = commit
    with caplog.at_level(logging.INFO, logger="onolys_api.events"):
        if winning_attempt == "exhausted":
            with pytest.raises(RetryError):
                discard_failed_upload(db, "uid1", "s1", "audio_unreadable")
        else:
            discard_failed_upload(db, "uid1", "s1", "audio_unreadable")

    assert len(attempts) >= 2 and attempts[0]
    if winning_attempt == "refund":
        (event,) = _refund_events(caplog)
        assert event["session_id"] == "s1" and event["reason"] == "audio_unreadable"
        assert event["reservation_month"] == PRIOR and attempts[1]
    else:
        assert _refund_events(caplog) == []
        if winning_attempt == "exhausted":
            rpc.rollback.assert_called_once()
        else:
            assert attempts[1] == []


@pytest.mark.parametrize(
    ("kind", "outcome"),
    [
        ("session", "success"),
        ("session", "already_held"),
        ("session", "exempt"),
        ("session", "cap"),
        ("session", "rollback"),
        ("interview", "success"),
        ("interview", "open_exists"),
        ("interview", "cap"),
        ("interview", "rollback"),
    ],
)
def test_charge_log_only_for_committed_charge_or_cap_rejection(
    usage_rpc, monkeypatch, caplog, kind, outcome
):
    db, rpc = usage_rpc
    uid, resource_id = "uid1", "resource1"
    defaults = LimitDefaults(0, 0) if outcome == "cap" else DEFAULTS
    monkeypatch.setattr(
        voice_service.slots, "open_interview_exists", lambda *args: outcome == "open_exists"
    )

    def get(ref, *, transaction):
        data = {}
        if ref.id == resource_id:
            data = {"uid": uid}
            if outcome == "already_held":
                data["charge"] = dict(HELD)
            elif outcome == "exempt":
                data["interview_id"] = "i1"
        return SimpleNamespace(id=ref.id, exists=bool(data), to_dict=lambda: data.copy())

    def events():
        return [r.fields for r in caplog.records if r.getMessage() == "usage_charge"]

    def commit(*, request, metadata):
        assert events() == []
        if outcome == "rollback":
            raise RuntimeError("test rollback")
        return SimpleNamespace(write_results=[], commit_time=None)

    def submit():
        if kind == "session":
            return transition_session(
                db, uid, resource_id, transition_plan(to="awaiting_input"), charge=defaults
            )
        doc = InterviewDoc(uid=uid, scenario_id="s1", voice="v1", reservation_month=PRIOR)
        return voice_service.create_interview_reserved(db, uid, resource_id, doc, defaults)

    monkeypatch.setattr(DocumentReference, "get", get)
    rpc.commit.side_effect = commit
    with caplog.at_level(logging.INFO, logger="onolys_api.events"):
        if outcome == "cap":
            with pytest.raises(ApiError) as error:
                submit()
            (event,) = events()
            expected = (
                ErrorCode.MONTHLY_CAP_REACHED if kind == "session" else ErrorCode.INTERVIEW_CAP_REACHED
            )
            assert error.value.code is event["error_code"] is expected
            assert event["outcome"] == "error"
            rpc.commit.assert_not_called()
        elif outcome == "rollback":
            with pytest.raises(RuntimeError, match="test rollback"):
                submit()
            assert events() == []
        else:
            submit()
            if outcome == "success":
                (event,) = events()
                assert event["outcome"] == "success" and "error_code" not in event
            else:
                assert events() == []
        if events():
            assert event["kind"] == kind and event[f"{kind}_id"] == resource_id
            assert event["uid_hash"] == log.uid_hash(uid)
