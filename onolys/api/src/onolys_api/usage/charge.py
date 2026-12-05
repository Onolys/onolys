"""Usage charge/refund transactions on the session `charge`, and run slot release.

A session's upload unit is charged at submit and refunded inside the transaction that writes
`failed` (`settle_failure_charge`); releasing a run's `active_runs` slot never touches usage.
"""

from google.api_core.exceptions import NotFound as GoogleNotFound
from pydantic import ValidationError

from onolys_api.external.firestore.store import Db, NotFoundError, in_transaction, owned
from onolys_api.tasks.errors import kind_for_code
from onolys_api.usage.limits import LimitDefaults, decide_charge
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


def release_run_in_transaction(txn, run_ref, run: dict, user_ref, user: dict) -> bool:
    """Give the run's `active_runs` slot back, once (all reads already done): shared by
    `release_run_slot`, cancel, the sweep, publication and the failure writers. Never touches
    usage: refunds live on the session `charge`. False when the run was already released."""
    if run.get("released"):
        return False
    txn.update(run_ref, {"released": True})
    if user.get("active_runs", 0) > 0:
        txn.set(user_ref, {"active_runs": user["active_runs"] - 1}, merge=True)
    return True


def release_run_slot(db: Db, uid: str, sid: str, run_id: str) -> bool:
    """Release a run's slot once. Raises NotFoundError when the run or its session is gone."""
    owned(db.client.document(paths.session(sid)), uid)
    run_ref = db.client.document(paths.child(sid, c.RUNS_COLLECTION, run_id))
    user_ref = db.client.document(paths.document(c.USERS_COLLECTION, uid))

    def txn_fn(txn) -> bool:
        run_snap = run_ref.get(transaction=txn)
        if not run_snap.exists:
            raise NotFoundError()
        user = user_ref.get(transaction=txn).to_dict() or {}
        return release_run_in_transaction(txn, run_ref, run_snap.to_dict() or {}, user_ref, user)

    try:
        return in_transaction(db, txn_fn)
    except GoogleNotFound:  # the run's session was deleted under it
        raise NotFoundError() from None


# --- Monthly charge on the session doc (`session.charge = {month, units, state}`) ---


def charge_counted(charge: dict | None) -> bool:
    """Whether the session still holds a unit of the month's allowance: the one derivation of
    every `counted` (status doc, `SessionError`, cancel result). `refunded` and no charge: False."""
    return (charge or {}).get("state") == "held"


def refund_applies(failure) -> bool:
    """The refund rule over a stored failure (anything with `.code` and `.kind`): a system
    failure (`transient`, `permanent_internal`, unknown codes included) refunds, and so does
    `speakers_not_separated`; every other `user_file` failure keeps the unit."""
    kind = failure.kind or kind_for_code(failure.code)
    return kind != c.FAILURE_USER_FILE or failure.code == "speakers_not_separated"


def charge_month(session: dict, current: str) -> str:
    """The month whose usage doc a charge on this session touches: a `held` charge keeps its own
    month (so a top-up and its refund land on the same doc), anything else the `current` one."""
    charge = session.get("charge") or {}
    return charge["month"] if charge.get("state") == "held" and charge.get("month") else current


def read_charge_usage(db: Db, txn, uid: str, month: str | None):
    """Read the usage doc of `month` (a charge's month, never the current one). Call before any
    write in the transaction. Returns `(ref, data)`; `(None, {})` when there is no month."""
    if not month:
        return None, {}
    ref = db.client.document(paths.usage_month(uid, month))
    return ref, ref.get(transaction=txn).to_dict() or {}


def units_to_take(session: dict, month: str, units: int) -> tuple[str, int]:
    """The month a charge lands on and the extra units it must take for `units`: the whole `units`
    when nothing is held, else the difference to the held charge (0 or less: nothing to take)."""
    held = session.get("charge") or {}
    if held.get("state") == "held":
        return held["month"], units - held.get("units", 1)
    return month, units


def precheck_cap(
    db: Db, uid: str, session: dict, month: str, units: int, defaults: LimitDefaults
) -> None:
    """Read-only twin of `charge_in_transaction`'s cap rule (same `decide_charge`), for work done
    before the charge (paid detection): raises 429 `monthly_cap_reached` when the units do not
    fit. Never writes; the in-transaction check stays authoritative."""
    if session.get("interview_id"):
        return
    month, extra = units_to_take(session, month, units)
    if extra <= 0:
        return
    user = db.client.document(paths.document(c.USERS_COLLECTION, uid)).get().to_dict() or {}
    usage = db.client.document(paths.usage_month(uid, month)).get().to_dict() or {}
    if decide_charge(user, usage, "eval", defaults, extra) != "ok":
        raise ApiError.of(429, "monthly_cap_reached", c.MONTHLY_MESSAGE, period="month")


def charge_in_transaction(
    txn, session_ref, session: dict, usage_ref, usage: dict, user: dict, uid: str, month: str,
    units: int, defaults: LimitDefaults,
) -> bool:
    """Make the session's charge cover `units` of the month's upload allowance, in the caller's
    transaction (all reads, incl. `read_charge_usage` of `charge_month`, already done): takes all
    `units` when nothing is held, or only the difference when a `held` charge covers fewer (a run
    bigger than the submit). Returns False with nothing written when the held charge already covers
    `units` or the session is linked to an interview (never charged); raises 429
    `monthly_cap_reached` when the units do not fit."""
    if session.get("interview_id"):
        return False
    month, extra = units_to_take(session, month, units)
    if extra <= 0:
        return False
    if decide_charge(user, usage, "eval", defaults, extra) != "ok":
        raise ApiError.of(429, "monthly_cap_reached", c.MONTHLY_MESSAGE, period="month")
    field = c.KIND_FIELD["eval"]
    txn.set(
        usage_ref, {"uid": uid, "month": month, field: usage.get(field, 0) + extra}, merge=True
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


def read_failure_charge(db: Db, txn, uid: str, session: dict):
    """Read the usage doc a failing session may be refunded on. Call before any write; returns
    `(None, {})` when the session holds no charge."""
    charge = session.get("charge") or {}
    month = charge.get("month") if charge.get("state") == "held" else None
    return read_charge_usage(db, txn, uid, month)


def settle_failure_charge(
    txn, session_ref, session: dict, usage_ref, usage: dict, error, refundable: bool = True
) -> bool:
    """The one refund hook of the failure writers, run in the transaction that writes `failed`
    (reads from `read_failure_charge` done). Refunds a `held` charge when the failure's rule
    says so (`refund_applies`) and `refundable`. Returns whether the failure still counts
    against the month: True while the charge is held, False once refunded or never held."""
    if charge_counted(session.get("charge")) and refundable and refund_applies(error):
        return not refund_in_transaction(txn, session_ref, session, usage_ref, usage)
    return charge_counted(session.get("charge"))
