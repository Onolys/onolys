"""Usage reservation, run-end release and refund transactions.

Only a user/file fault after the model started is ever counted; interview-linked runs are never
counted (they are created `counted=False`, so a release never gives anything back for them).
`should_refund` (used by the run task) and `release_once` (used by session deletion) are the
public helpers; both are run-end only.
"""

from google.api_core.exceptions import NotFound as GoogleNotFound
from pydantic import ValidationError

from onolys_api.external.firestore.store import Db, NotFoundError, in_transaction, owned
from onolys_api.runs import docs as run_docs
from onolys_api.tasks.errors import kind_for_code
from onolys_api.usage.limits import (
    Kind,
    LimitDefaults,
    ReserveUsageOutcome,
    decide_charge,
    decide_reserve,
)
from onolys_api.utils import constants as c
from onolys_api.utils import paths
from onolys_api.utils.errors import ApiError


def invalid_run_snapshot(exc: ValidationError) -> bool:
    """Only malformed pinned inputs, never unrelated document validation failures."""
    fields = {"change_goal", "clinician_speaker", "language", "transcript_sha256", "stt"}
    errors = exc.errors(include_input=False)
    return exc.title == "RunDoc" and bool(errors) and all(
        error["loc"] and error["loc"][0] in fields for error in errors
    )


def should_refund(kind: str, llm_started: bool) -> bool:
    """A system failure (`transient`, `permanent_internal`) always refunds, whether or not the
    model was called. A `user_file` failure refunds only if no attempt called the evaluation
    (`llm_started` on the run doc, persisted across attempts)."""
    if kind == c.FAILURE_USER_FILE:
        return not llm_started
    return True


def release_once(
    db, uid: str, sid: str, run_id: str, refund: bool, date: str | None
) -> bool | None:
    """Hand the cap slot back at most once per run: one db transaction checks and sets the
    `released` flag and moves the counters, so a crash or a concurrent caller can neither leak
    the slot nor refund twice. Returns whether a unit of the user's limit was kept (the run was
    counted and not refunded; stored on the run doc, so a repeat call answers the same), or None
    when the run is gone."""
    try:
        release_run_slot(db, uid, sid, run_id, refund, date)
        return run_docs.get_run(db, uid, sid, run_id).unit_kept
    except NotFoundError:  # session deleted under the run: the delete already freed the slot
        return None


def reserve_usage(
    db: Db, uid: str, kind: Kind, date: str, defaults: LimitDefaults, max_active: int
) -> ReserveUsageOutcome:
    """Atomically reserve one daily unit and an eval active slot when both fit."""
    day_ref = db.client.document(paths.usage(uid, date))
    user_ref = db.client.document(paths.document(c.USERS_COLLECTION, uid))
    field = c.KIND_FIELD[kind]

    def txn_fn(txn) -> ReserveUsageOutcome:
        user = user_ref.get(transaction=txn).to_dict() or {}
        day = day_ref.get(transaction=txn).to_dict() or {}
        outcome = decide_reserve(user, day, kind, defaults, max_active)
        if outcome != "ok":
            return outcome
        txn.set(day_ref, {"uid": uid, "date": date, field: day.get(field, 0) + 1}, merge=True)
        if kind == "eval":
            txn.set(user_ref, {"active_runs": user.get("active_runs", 0) + 1}, merge=True)
        return "ok"

    return in_transaction(db, txn_fn)


def release_usage(db: Db, uid: str, kind: Kind, date: str, refund: bool, units: int = 1) -> None:
    """Return an active slot and optionally refund units on the reserved day."""
    day_ref = db.client.document(paths.usage(uid, date))
    user_ref = db.client.document(paths.document(c.USERS_COLLECTION, uid))
    field = c.KIND_FIELD[kind]

    def txn_fn(txn) -> None:
        user = user_ref.get(transaction=txn).to_dict() or {}
        day = day_ref.get(transaction=txn).to_dict() or {}
        if kind == "eval" and user.get("active_runs", 0) > 0:
            txn.set(user_ref, {"active_runs": user["active_runs"] - 1}, merge=True)
        if refund:
            if day.get(field, 0) > 0:
                txn.set(day_ref, {field: max(0, day[field] - units)}, merge=True)

    in_transaction(db, txn_fn)


def read_run_usage(db, txn, uid, run, date=None):
    """Read the usage documents for the run's reserved day."""
    day_key = run.get("cap_date") or date
    user_ref = db.client.document(paths.document(c.USERS_COLLECTION, uid))
    user = user_ref.get(transaction=txn).to_dict() or {}
    day_ref = db.client.document(paths.usage(uid, day_key)) if day_key else None
    day = (day_ref.get(transaction=txn).to_dict() or {}) if day_ref else {}
    return user_ref, user, day_ref, day


def run_unit_kept(run: dict, has_day: bool, refund: bool) -> bool | None:
    """Use the saved settlement or check whether the charge would survive a refund."""
    if run.get("released"):
        return run.get("unit_kept")
    return run.get("counted", True) and not (has_day and refund)


def release_run_in_transaction(
    txn, run_ref, run: dict, user_ref, user: dict, day_ref, day: dict, refund: bool
) -> bool:
    """The in-transaction release (all reads already done): shared by `release_run_slot` and
    `cancel_session`. `day_ref` is None when the run has no cap day to touch."""
    if run.get("released"):
        return False
    counted = run.get("counted", True)
    refunded = day_ref is not None and refund and counted
    txn.update(
        run_ref, {"released": True, "unit_kept": run_unit_kept(run, day_ref is not None, refund)},
    )
    if day_ref is not None:
        if user.get("active_runs", 0) > 0:
            txn.set(user_ref, {"active_runs": user["active_runs"] - 1}, merge=True)
        if refunded:
            field = c.KIND_FIELD["eval"]
            if day.get(field, 0) > 0:
                units = run.get("units", 1)
                txn.set(day_ref, {field: max(0, day[field] - units)}, merge=True)
    return True


def release_run_slot(
    db: Db, uid: str, sid: str, run_id: str, refund: bool, date: str | None
) -> bool:
    """Release a run once, using its pinned usage day ahead of the fallback date."""
    owned(db.client.document(paths.session(sid)), uid)
    run_ref = db.client.document(paths.child(sid, c.RUNS_COLLECTION, run_id))

    def txn_fn(txn) -> bool:
        run_snap = run_ref.get(transaction=txn)
        if not run_snap.exists:
            raise NotFoundError()
        run = run_snap.to_dict() or {}
        if run.get("released"):
            return False
        usage = read_run_usage(db, txn, uid, run, date)
        return release_run_in_transaction(txn, run_ref, run, *usage, refund)

    try:
        return in_transaction(db, txn_fn)
    except GoogleNotFound:  # the run's session was deleted under it
        raise NotFoundError() from None


# --- Monthly charge on the session doc (`session.charge = {month, units, state}`) ---


def refund_applies(failure) -> bool:
    """The refund rule over a stored failure (anything with `.code` and `.kind`): a system
    failure (`transient`, `permanent_internal`, unknown codes included) refunds, and so does
    `speakers_not_separated`; every other `user_file` failure keeps the unit."""
    kind = failure.kind or kind_for_code(failure.code)
    return kind != c.FAILURE_USER_FILE or failure.code == "speakers_not_separated"


def read_charge_usage(db: Db, txn, uid: str, month: str | None):
    """Read the usage doc of `month` (a charge's month, never the current one). Call before any
    write in the transaction. Returns `(ref, data)`; `(None, {})` when there is no month."""
    if not month:
        return None, {}
    ref = db.client.document(paths.usage_month(uid, month))
    return ref, ref.get(transaction=txn).to_dict() or {}


def charge_in_transaction(
    txn, session_ref, session: dict, usage_ref, usage: dict, user: dict, uid: str, month: str,
    units: int, defaults: LimitDefaults,
) -> bool:
    """Take `units` of the month's upload allowance and mark the session charge `held`, in the
    caller's transaction (all reads, incl. `read_charge_usage`, already done). Returns False
    with nothing written when the session is already `held` (repeat submit) or linked to an
    interview (never charged); raises 429 `monthly_cap_reached` when the units do not fit."""
    if session.get("interview_id") or (session.get("charge") or {}).get("state") == "held":
        return False
    if decide_charge(user, usage, "eval", defaults, units) != "ok":
        raise ApiError.of(429, "monthly_cap_reached", c.MONTHLY_MESSAGE, period="month")
    field = c.KIND_FIELD["eval"]
    txn.set(
        usage_ref, {"uid": uid, "month": month, field: usage.get(field, 0) + units}, merge=True
    )
    txn.set(
        session_ref, {"charge": {"month": month, "units": units, "state": "held"}}, merge=True
    )
    return True


def refund_in_transaction(txn, session_ref, session: dict, usage_ref, usage: dict) -> bool:
    """Give a `held` charge back to the usage doc of `charge.month` and mark it `refunded`, in
    the caller's transaction (reads done; the caller applied `refund_applies`). `charge.state`
    is the idempotency key: any other state returns False and writes nothing."""
    charge = session.get("charge") or {}
    if charge.get("state") != "held" or usage_ref is None:
        return False
    field = c.KIND_FIELD["eval"]
    txn.set(usage_ref, {field: max(0, usage.get(field, 0) - charge.get("units", 1))}, merge=True)
    txn.set(session_ref, {"charge": {"state": "refunded"}}, merge=True)
    return True
