"""The monthly allowance: one `Usage` object owns every usage-doc read/write and refund decision.

A session's upload unit (or an interview's unit) is taken once, at submit (create), and held until
a refund (a failure that is not the user's fault, final: nothing restarts the session) or until
the report is delivered / the user cancels (the unit stays used).
"""

import logging
from datetime import datetime
from typing import Any

from onolys_api.external.firestore.doc import utcnow
from onolys_api.external.firestore.store import Db
from onolys_api.usage import docs as usage_docs
from onolys_api.usage.limits import (
    ChargeOutcome,
    Kind,
    LimitDefaults,
    PeriodUsage,
    UsageSnapshot,
    decide_charge,
    effective_cap,
    resets_at,
    utc_month,
)
from onolys_api.utils import constants as c
from onolys_api.utils import log, paths
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import ChargeState, TaskStatus
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.errors import ApiError


def charge_counted(charge: dict | None) -> bool:
    """Whether the session still holds a unit of the month's allowance: the one derivation of
    every `counted` (status doc, `SessionError`, cancel result). `refunded` and no charge: False."""
    return (charge or {}).get("state") == ChargeState.HELD.value


def refund_applies(failure) -> bool:
    """The refund rule over a stored failure (anything with a `.code`): a code in the registry
    refunds as its entry says; a code that is not in it (unknown or missing) keeps the unit,
    whatever its stored kind."""
    known = ErrorCode.from_code(failure.code)
    return known.refund if known is not None else False


def interview_refundable(data: dict[str, Any], now: datetime, threshold_s: float) -> bool:
    """Refund rule for a settling interview: the best known elapsed time is under
    `threshold_s`. A still-connected relay's last checkpoint is aged by `now - seen_at`, so a stale
    `duration_s` cannot be used to dodge the charge. `created` (never live) is 0 s."""
    elapsed = float(data.get("duration_s") or 0.0)
    seen = data.get("seen_at")
    if seen is not None and data.get("disconnected_at") is None:
        elapsed += max(0.0, (now - seen).total_seconds())
    return elapsed < threshold_s


RefundLog = dict[str, str | None]


def _usage_fields(uid: str, kind: Kind, resource_id: str) -> dict[str, str]:
    """Identify the affected resource and hash the owner for usage logs."""
    interview = kind == "interview"
    return {
        "uid_hash": log.uid_hash(uid),
        "kind": "interview" if interview else "session",
        "interview_id" if interview else "session_id": resource_id,
    }


def log_refund(fields: RefundLog | None) -> None:
    """Emit the refund from the winning transaction callback, if it refunded."""
    if fields is not None:
        log.emit("usage_refund", **fields)


def log_charge(uid: str, kind: Kind, resource_id: str, *, error: ApiError | None = None) -> None:
    """Record a committed charge or the authoritative monthly cap rejection."""
    cap_error = (
        ErrorCode.INTERVIEW_CAP_REACHED if kind == "interview" else ErrorCode.MONTHLY_CAP_REACHED
    )
    if error is not None and error.code != cap_error:
        return
    log.emit(
        "usage_charge", logging.INFO if error is None else logging.WARNING,
        outcome="success" if error is None else "error",
        error_code=error.code if error is not None else None,
        **_usage_fields(uid, kind, resource_id),
    )  # fmt: skip


class Usage:
    """Charge and refund one unit of the monthly allowance inside the caller's transaction.

    Build with `Usage.session(...)` or `Usage.interview(...)`: construction reads nothing, so a
    path that never charges or refunds costs no usage reads. `charge` and `refund` do their own
    reads and then their writes; call them BEFORE the caller's own first write in the transaction
    (Firestore requires every read before any write). Both update the in-memory `doc`, so
    `counted` is right afterwards, also after a no-op.
    """

    @staticmethod
    def view(db: Db, settings: Settings, uid: str, now: datetime | None = None) -> UsageSnapshot:
        """Used / cap / resets_at per kind (UTC month), per-user overrides applied."""
        now = now or utcnow()
        user = usage_docs.get_user(db, uid)
        user_d = user.model_dump() if user is not None else None
        defaults = LimitDefaults.from_settings(settings)
        month = usage_docs.get_usage_month(db, uid, utc_month(now))
        reset = resets_at(now)

        def kind_usage(kind: Kind, used: int) -> PeriodUsage:
            cap = effective_cap(user_d, kind, defaults)
            return PeriodUsage(used=used, cap=cap, resets_at=reset)

        return UsageSnapshot(
            eval=kind_usage("eval", month.runs), interview=kind_usage("interview", month.interviews)
        )

    @staticmethod
    def precheck_cap(db: Db, settings: Settings, uid: str, units: int = 1) -> None:
        """Read-only twin of `charge`'s cap rule (same `decide_charge`), for paid work done before
        the charge: raises 429 `monthly_cap_reached` when `units` do not fit this month. Never
        writes; the in-transaction check in `charge` stays authoritative."""
        user = usage_docs.get_user(db, uid)
        month = usage_docs.get_usage_month(db, uid, utc_month())
        outcome = decide_charge(
            user.model_dump() if user is not None else None,
            {c.KIND_FIELD["eval"]: month.runs}, "eval",
            LimitDefaults.from_settings(settings), units,
        )
        if outcome is not ChargeOutcome.OK:
            raise ApiError(ErrorCode.MONTHLY_CAP_REACHED, period="month")

    def __init__(self, kind: Kind, db: Db, txn, uid: str, ref, doc: dict[str, Any]) -> None:
        self._kind: Kind = kind
        self._db = db
        self._txn = txn
        self._uid = uid
        self._ref = ref
        self._doc = doc
        self.refund_log: RefundLog | None = None

    @classmethod
    def session(cls, db: Db, txn, uid: str, ref, doc: dict[str, Any]) -> "Usage":
        """The upload unit held on the session doc `doc` (`charge = {month, units, state}`)."""
        return cls("eval", db, txn, uid, ref, doc)

    @classmethod
    def interview(cls, db: Db, txn, uid: str, ref, doc: dict[str, Any]) -> "Usage":
        """The interview unit of the interview doc `doc`:
        charged at create on `reservation_month`, refunded once. `refund` writes only the usage doc
        and sets `refunded` on `doc`; the caller stores `doc` with its own write."""
        return cls("interview", db, txn, uid, ref, doc)

    @property
    def counted(self) -> bool:
        """Session: a held charge. Interview: charged (every interview is) and not refunded."""
        if self._kind == "interview":
            return not self._doc.get("refunded")
        return charge_counted(self._doc.get("charge"))

    def charge(self, units: int = 1, *, defaults: LimitDefaults) -> bool:
        """Take `units` from the month's allowance (the cap is checked here, only here). Returns
        True when charged. A session returns False, reading and writing nothing, when it is linked
        to an interview (never charged) or already holds a charge (charged once, no top-up). Raises
        429 `monthly_cap_reached` (session) / `interview_cap_reached` (interview) over the cap."""
        if self._kind == "interview":
            return self._charge_interview(defaults)
        if self._doc.get("interview_id") or charge_counted(self._doc.get("charge")):
            return False
        month = utc_month()
        user, usage_ref, usage = self._read_for_charge(month)
        if decide_charge(user, usage, "eval", defaults, units) is not ChargeOutcome.OK:
            raise ApiError(ErrorCode.MONTHLY_CAP_REACHED, period="month")
        self._add(usage_ref, usage, month, units)
        charge = {"month": month, "units": units, "state": ChargeState.HELD.value}
        self._txn.set(self._ref, {"charge": charge}, merge=True)
        self._doc["charge"] = charge
        return True

    def refund(
        self, error=None, *, run_status: TaskStatus | None = None, reason: str | None = None
    ) -> bool:
        """Return a held session charge unless coding finished or the failure keeps the unit.

        A refund sets `refund_log` for the caller to emit after commit. A no-op does no usage I/O.
        """
        if run_status == c.TASK_DONE:
            return False
        charge = self._doc.get("charge") or {}
        if not charge_counted(charge) or not charge.get("month"):
            return False
        if error is not None and not refund_applies(error):
            return False
        usage_ref, usage = self._read_usage(charge["month"])
        self._add(usage_ref, usage, charge["month"], -charge.get("units", 1))
        self._txn.set(self._ref, {"charge": {"state": ChargeState.REFUNDED.value}}, merge=True)
        self._doc["charge"] = {"state": ChargeState.REFUNDED.value}
        self._record_refund(charge["month"], error, reason)
        return True

    def refund_interview(
        self, now: datetime, settings: Settings, *, reason: str, start_failed: bool = False
    ) -> bool:
        """Return a short interview's unit or reverse a failed start.

        The caller stores the updated interview in the same transaction.
        """
        if self._doc.get("refunded") or (
            not start_failed
            and not interview_refundable(self._doc, now, settings.ai_abandon_count_seconds)
        ):
            return False
        month = self._doc["reservation_month"]
        usage_ref, usage = self._read_usage(month)
        self._add(usage_ref, usage, month, -1)
        self._doc["refunded"] = True  # `doc` is the caller's dict: it stores it with its own write
        self._record_refund(month, None, reason)
        return True

    # --- private raw helpers ---

    def _charge_interview(self, defaults: LimitDefaults) -> bool:
        """Take one interview unit from the month recorded on the interview."""
        month = self._doc["reservation_month"]
        user, usage_ref, usage = self._read_for_charge(month)
        if decide_charge(user, usage, "interview", defaults) is not ChargeOutcome.OK:
            raise ApiError(ErrorCode.INTERVIEW_CAP_REACHED, period="month")
        self._add(usage_ref, usage, month, 1)
        return True

    def _record_refund(self, month: str, error, reason: str | None) -> None:
        """Collect safe refund details for the enclosing transaction to return."""
        self.refund_log = {
            **_usage_fields(self._uid, self._kind, self._ref.id),
            "error_code": getattr(error, "code", None),
            "reason": reason,
            "reservation_month": month,
        }

    def _usage_ref(self, month: str):
        """Point to this owner's counters for the given UTC month."""
        return self._db.client.document(paths.usage_month(self._uid, month))

    def _read_usage(self, month: str):
        """Read the month's counters, treating a missing usage document as empty."""
        ref = self._usage_ref(month)
        return ref, ref.get(transaction=self._txn).to_dict() or {}

    def _read_for_charge(self, month: str):
        """The user doc (cap overrides) and the month's usage doc; reads only."""
        user_ref = self._db.client.document(paths.document(c.USERS_COLLECTION, self._uid))
        user = user_ref.get(transaction=self._txn).to_dict() or {}
        usage_ref, usage = self._read_usage(month)
        return user, usage_ref, usage

    def _add(self, usage_ref, usage: dict[str, Any], month: str, delta: int) -> None:
        """Write the month's counter changed by `delta` (never below 0). `uid`/`month` are merged
        so a missing usage doc is created."""
        field = c.KIND_FIELD[self._kind]
        new = {"uid": self._uid, "month": month, field: max(0, usage.get(field, 0) + delta)}
        self._txn.set(usage_ref, new, merge=True)
