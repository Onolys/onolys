"""`Usage` (session and interview), `charge_counted`, `refund_applies`, `interview_refundable`.

The pure tests need no database. Db-level tests run against the isolated local Firestore emulator.
"""

import logging
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from google.api_core.exceptions import Aborted
from google.cloud.firestore_v1.transaction import Transaction
from pipeline.test_first_run import repo  # noqa: F401  (fixture)

from onolys_api.external.firestore.store import in_transaction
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
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import SESSION_STATUS_COLLECTION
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
SETTINGS = Settings(env="test", ai_abandon_count_seconds=30)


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
    ("doc", "error", "run_status"),
    [
        ({}, None, None),  # no charge
        ({"charge": {"state": "refunded"}}, None, None),  # already refunded
        ({"charge": dict(HELD)}, None, "done"),  # report already delivered
        ({"charge": dict(HELD)}, SessionError(code="no_speech"), "running"),  # user's fault: kept
    ],
)
def test_session_refund_false_reads_and_writes_nothing(doc, error, run_status):
    db, txn, ref = _untouched()
    before = dict(doc.get("charge") or {})
    usage = Usage.session(db, txn, "u1", ref, doc)
    assert usage.refund(error, run_status=run_status) is False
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
    assert done.refund_interview(NOW, SETTINGS, reason="ended") is False
    assert done.counted is False
    live = Usage.interview(db, txn, "u1", ref, {"duration_s": 60, "reservation_month": PRIOR})
    assert live.refund_interview(NOW, SETTINGS, reason="ended") is False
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


def test_completed_run_keeps_the_unit(repo):  # noqa: F811
    uid, month = _uid(), caps.utc_month()
    sid = _session(repo, uid)
    _session_step(repo, uid, sid, lambda u: u.charge(defaults=DEFAULTS))
    got = _session_step(repo, uid, sid, lambda u: u.refund(run_status="done"))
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
    def twice(usage):
        return (
            usage.refund_interview(NOW, SETTINGS, reason="ended"),
            usage.refund_interview(NOW, SETTINGS, reason="ended"),
        )

    assert _interview_step(repo, uid, iid, twice) == (
        (True, False), False,
    )  # the second call, on the in-memory doc, is a no-op
    assert _interviews(repo, uid, "2026-11") == 2
    assert _interviews(repo, uid, caps.utc_month()) == 0
    stored = repo.client.document(paths.document("interviews", iid)).get().to_dict()
    assert "refunded" not in stored  # the caller stores the doc with its own write


def test_interview_refund_not_refundable_changes_nothing(repo):  # noqa: F811
    uid = _uid()
    _usage(repo, uid, "2026-11", interviews=3)
    iid = _interview(repo, uid, duration_s=60)
    assert _interview_step(
        repo, uid, iid, lambda u: u.refund_interview(NOW, SETTINGS, reason="ended")
    ) == (False, True)
    assert _interviews(repo, uid, "2026-11") == 3


def test_interview_refund_creates_a_missing_usage_doc_and_clamps_at_zero(repo):  # noqa: F811
    uid = _uid()
    iid = _interview(repo, uid)
    assert _interview_step(
        repo, uid, iid, lambda u: u.refund_interview(NOW, SETTINGS, reason="ended")
    ) == (True, False)
    doc = usage_docs.get_usage_month(repo, uid, "2026-11")
    assert (doc.uid, doc.month, doc.interviews) == (uid, "2026-11", 0)
    assert repo.client.document(paths.usage_month(uid, "2026-11")).get().exists


# --- Emulator: usage events from the transaction callers.


@pytest.fixture
def usage_events(caplog):
    caplog.set_level(logging.INFO, logger="onolys_api.events")
    return lambda name: [record.fields for record in caplog.records if record.getMessage() == name]


@pytest.fixture
def watch_usage_commits(monkeypatch, usage_events):
    original = Transaction._commit

    def watch(event_name, *, first_error=None):
        attempts = []

        def commit(txn):
            assert usage_events(event_name) == []
            attempts.append(txn)
            if first_error is not None and len(attempts) == 1:
                raise first_error
            return original(txn)

        monkeypatch.setattr(Transaction, "_commit", commit)
        return attempts

    return watch


def test_session_failure_logs_one_usage_refund_event(repo, usage_events):  # noqa: F811
    uid = _uid()
    sid = _session(repo, uid, state="validating", charge=dict(HELD))
    status = repo.client.document(paths.document(SESSION_STATUS_COLLECTION, sid))
    status.set({"uid": uid, "state": "validating"})
    _usage(repo, uid, PRIOR, runs=2)
    plan = transition_plan(to="failed", error=SessionError(code="upstream_unavailable"))

    transition_session(repo, uid, sid, plan)

    (event,) = usage_events("usage_refund")
    assert event["kind"] == "session"
    assert event["session_id"] == sid
    assert event["error_code"] == "upstream_unavailable"
    assert event["reservation_month"] == PRIOR
    assert event["uid_hash"] == log.uid_hash(uid)
    assert _runs(repo, uid, PRIOR) == 1
    assert _stored_charge(repo, sid)["state"] == "refunded"


def test_interview_refund_logs_one_usage_refund_event(repo, usage_events):  # noqa: F811
    uid = _uid()
    iid = _interview(repo, uid, PRIOR, scenario_id="s1", voice="v1")
    _usage(repo, uid, PRIOR, interviews=2)

    for _ in range(2):
        voice_service.transition_interview(
            repo, uid, iid, ("created",), "abandoned", settlement=(NOW, SETTINGS)
        )

    (event,) = usage_events("usage_refund")
    assert event["kind"] == "interview"
    assert event["interview_id"] == iid
    assert event["reason"] == "abandoned"
    assert event["reservation_month"] == PRIOR
    assert _interviews(repo, uid, PRIOR) == 1


@pytest.mark.parametrize(
    ("kind", "doc", "kwargs"),
    [
        ("eval", {"charge": dict(HELD)}, {"run_status": "done"}),
        ("eval", {"charge": dict(HELD)}, {"error": SessionError(code="no_speech")}),
        ("eval", {"charge": {"month": PRIOR, "state": "refunded"}}, {}),
        ("eval", {}, {}),
        ("interview", {"duration_s": 60}, {}),
        ("interview", {"refunded": True}, {}),
    ],
)
def test_no_refund_logs_no_event(repo, usage_events, kind, doc, kwargs):  # noqa: F811
    uid = _uid()

    def refund(usage):
        outcome = (
            usage.refund(**kwargs)
            if kind == "eval"
            else usage.refund_interview(NOW, SETTINGS, reason="ended")
        )
        assert outcome is False
        return usage.refund_log

    if kind == "eval":
        fields, _ = _session_step(repo, uid, _session(repo, uid, **doc), refund)
    else:
        fields, _ = _interview_step(repo, uid, _interview(repo, uid, PRIOR, **doc), refund)

    log_refund(fields)
    assert usage_events("usage_refund") == []


@pytest.mark.parametrize("outcome", ["retry", "already_discarded", "rollback"])
def test_discard_logs_refund_only_from_committing_attempt(
    repo, usage_events, watch_usage_commits, outcome  # noqa: F811
):
    uid = _uid()
    code = "audio_unreadable"
    session = {"state": "validating", "charge": dict(HELD)}
    if outcome == "already_discarded":
        session.update(state="deleting", discard_code=code)
    sid = _session(repo, uid, **session)
    _usage(repo, uid, PRIOR, runs=2)
    status_ref = repo.client.document(paths.document(SESSION_STATUS_COLLECTION, sid))
    first_error = {
        "retry": Aborted("test conflict"),
        "rollback": RuntimeError("test rollback"),
    }.get(outcome)
    attempts = watch_usage_commits("usage_refund", first_error=first_error)

    if outcome == "rollback":
        with pytest.raises(RuntimeError, match="test rollback"):
            discard_failed_upload(repo, uid, sid, code)
        assert _stored_charge(repo, sid) == HELD
        assert not status_ref.get().exists
    else:
        discard_failed_upload(repo, uid, sid, code)
        assert not repo.client.document(paths.session(sid)).get().exists

    if outcome == "retry":
        # The injected abort can leave emulator locks that cause additional retries.
        assert len(attempts) >= 2
        (event,) = usage_events("usage_refund")
        assert event["session_id"] == sid and event["reason"] == code
        assert event["reservation_month"] == PRIOR and "error_code" not in event
        assert status_ref.get().to_dict()["error_code"] == code
        assert _runs(repo, uid, PRIOR) == 1
    else:
        assert len(attempts) == 1
        assert usage_events("usage_refund") == []
        assert _runs(repo, uid, PRIOR) == 2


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
    repo, usage_events, watch_usage_commits, kind, outcome  # noqa: F811
):
    uid = _uid()
    if kind == "session":
        month = caps.utc_month()
        held = {**HELD, "month": month}
        fields = {"already_held": {"charge": held}, "exempt": {"interview_id": "i1"}}
        resource_id = _session(repo, uid, state="created", **fields.get(outcome, {}))
        path = paths.session(resource_id)
        status = repo.client.document(paths.document(SESSION_STATUS_COLLECTION, resource_id))
        status.set({"uid": uid, "state": "created"})
        before = DEFAULTS.eval_month if outcome == "cap" else int(outcome == "already_held")
        _usage(repo, uid, month, runs=before)

        def submit():
            return transition_session(
                repo, uid, resource_id, transition_plan(to="awaiting_input"), charge=DEFAULTS
            )

        expected = ErrorCode.MONTHLY_CAP_REACHED
    else:
        month = PRIOR
        resource_id = uuid.uuid4().hex
        path = paths.document("interviews", resource_id)
        if outcome == "open_exists":
            _interview(repo, uid, month)
        before = DEFAULTS.interview_month if outcome == "cap" else int(outcome == "open_exists")
        _usage(repo, uid, month, interviews=before)
        doc = InterviewDoc(uid=uid, scenario_id="s1", voice="v1", reservation_month=month)

        def submit():
            return voice_service.create_interview_reserved(repo, uid, resource_id, doc, DEFAULTS)

        expected = ErrorCode.INTERVIEW_CAP_REACHED

    first_error = RuntimeError("test rollback") if outcome == "rollback" else None
    attempts = watch_usage_commits("usage_charge", first_error=first_error)
    if outcome == "cap":
        with pytest.raises(ApiError) as error:
            submit()
        assert error.value.code is expected
    elif outcome == "rollback":
        with pytest.raises(RuntimeError, match="test rollback"):
            submit()
    else:
        result = submit()
        if outcome == "open_exists":
            assert result == "open_exists"

    assert len(attempts) == (0 if outcome == "cap" else 1)
    events = usage_events("usage_charge")
    if outcome in {"success", "cap"}:
        (event,) = events
        assert event["kind"] == kind and event[f"{kind}_id"] == resource_id
        assert event["uid_hash"] == log.uid_hash(uid)
        if outcome == "cap":
            assert event["outcome"] == "error" and event["error_code"] is expected
        else:
            assert event["outcome"] == "success" and "error_code" not in event
    else:
        assert events == []

    usage = usage_docs.get_usage_month(repo, uid, month)
    after = before + int(outcome == "success")
    stored = repo.client.document(path).get()
    if kind == "session":
        assert usage.runs == after
        state = "created" if outcome in {"cap", "rollback"} else "awaiting_input"
        assert stored.to_dict()["state"] == state
        charge = held if outcome in {"success", "already_held"} else None
        assert stored.to_dict().get("charge") == charge
    else:
        assert usage.interviews == after
        assert stored.exists == (outcome == "success")
