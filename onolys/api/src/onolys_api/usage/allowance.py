"""The monthly allowance: one `Usage` object owns every usage-doc read/write and refund decision.

A session's upload unit (or an interview's unit) is taken once, at submit (create), and held until
a refund (a failure that is not the user's fault, final: nothing restarts the session) or until
the report is delivered / the user cancels (the unit stays used).
"""

from datetime import datetime
from typing import Any

from onolys_api.external.firestore.store import Db
from onolys_api.usage.limits import Kind, LimitDefaults, decide_charge, utc_month
from onolys_api.utils import constants as c
from onolys_api.utils import log, paths
from onolys_api.utils.constants import CHARGE_HELD, CHARGE_REFUNDED
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.errors import ApiError


def charge_counted(charge: dict | None) -> bool:
    """Whether the session still holds a unit of the month's allowance: the one derivation of
    every `counted` (status doc, `SessionError`, cancel result). `refunded` and no charge: False."""
    return (charge or {}).get("state") == CHARGE_HELD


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


class Usage:
    """Charge and refund one unit of the monthly allowance inside the caller's transaction.

    Build with `Usage.session(...)` or `Usage.interview(...)`: construction reads nothing, so a
    path that never charges or refunds costs no usage reads. `charge` and `refund` do their own
    reads and then their writes; call them BEFORE the caller's own first write in the transaction
    (Firestore requires every read before any write). Both update the in-memory `doc`, so
    `counted` is right afterwards, also after a no-op.
    """

    def __init__(self, kind: Kind, db: Db, txn, uid: str, ref, doc: dict[str, Any]) -> None:
        self._kind: Kind = kind
        self._db = db
        self._txn = txn
        self._uid = uid
        self._ref = ref
        self._doc = doc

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
        if decide_charge(user, usage, "eval", defaults, units) != "ok":
            raise ApiError.of(429, ErrorCode.MONTHLY_CAP_REACHED, period="month")
        self._add(usage_ref, usage, month, units)
        charge = {"month": month, "units": units, "state": CHARGE_HELD}
        self._txn.set(self._ref, {"charge": charge}, merge=True)
        self._doc["charge"] = charge
        return True

    def refund(
        self, error=None, *, refundable: bool = True, reason: str | None = None
    ) -> bool:
        """Give the held unit back to the usage doc of its own month. A session refunds a `held`
        charge when `refundable` and (`error is None` or `refund_applies(error)`); an interview
        refunds when `refundable` and not yet refunded (the interview doc is not written). Returns
        True only when this call refunded; False reads and writes nothing. Every actual refund
        logs one `usage_refund` event (`error_code` from `error`, else the caller's `reason`)."""
        if not refundable:
            return False
        if self._kind == "interview":
            return self._refund_interview(reason)
        charge = self._doc.get("charge") or {}
        if not charge_counted(charge) or not charge.get("month"):
            return False
        if error is not None and not refund_applies(error):
            return False
        usage_ref, usage = self._read_usage(charge["month"])
        self._add(usage_ref, usage, charge["month"], -charge.get("units", 1))
        self._txn.set(self._ref, {"charge": {"state": CHARGE_REFUNDED}}, merge=True)
        self._doc["charge"] = {"state": CHARGE_REFUNDED}
        self._log_refund(charge["month"], error, reason)
        return True

    # --- private raw helpers ---

    def _charge_interview(self, defaults: LimitDefaults) -> bool:
        month = self._doc["reservation_month"]
        user, usage_ref, usage = self._read_for_charge(month)
        if decide_charge(user, usage, "interview", defaults) != "ok":
            raise ApiError.of(429, ErrorCode.INTERVIEW_CAP_REACHED, period="month")
        self._add(usage_ref, usage, month, 1)
        return True

    def _refund_interview(self, reason: str | None) -> bool:
        if self._doc.get("refunded"):
            return False
        month = self._doc["reservation_month"]
        usage_ref, usage = self._read_usage(month)
        self._add(usage_ref, usage, month, -1)
        self._doc["refunded"] = True  # `doc` is the caller's dict: it stores it with its own write
        self._log_refund(month, None, reason)
        return True

    def _log_refund(self, month: str, error, reason: str | None) -> None:
        """The `usage_refund` event, for Cloud Logging queries on refund patterns. The id field
        is `session_id` or `interview_id` by kind."""
        interview = self._kind == "interview"
        ids = {"interview_id" if interview else "session_id": self._ref.id}
        log.emit(
            "usage_refund", uid_hash=log.uid_hash(self._uid),
            kind="interview" if interview else "session",
            error_code=getattr(error, "code", None), reason=reason,
            reservation_month=month, **ids,
        )  # fmt: skip

    def _usage_ref(self, month: str):
        return self._db.client.document(paths.usage_month(self._uid, month))

    def _read_usage(self, month: str):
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
