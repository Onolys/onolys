"""Interview documents (`interviews/{id}`) and their named operations."""

from datetime import datetime
from typing import Any

from google.cloud import firestore
from pydantic import BaseModel, Field, PrivateAttr, model_validator

from onolys_api.external.firestore.doc import Doc, utcnow
from onolys_api.external.firestore.store import (
    Db,
    create_doc,
    get_doc,
    query,
    update_doc,
)
from onolys_api.utils import constants as c
from onolys_api.utils import paths
from onolys_api.utils.constants import (
    INTERVIEW_CREATED,
    INTERVIEW_OPEN_STATES,
    InterviewState,
)
from onolys_api.utils.http import ClientInfo


class RelayInfo(BaseModel):
    """Which voice relay build served an interview; written by the relay at connect."""

    relay_version: str | None = None  # GIT_SHA
    relay_revision: str | None = None  # K_REVISION


def backfill_reservation_month(data: dict[str, Any]) -> dict[str, Any]:
    """Pre-SP04-Task-7 interview docs stored `reservation_date` ("YYYY-MM-DD", UTC) and no
    `reservation_month`. Return `data` with the month derived from it (first 7 chars) and the old
    field dropped; unchanged if it has the month already, or has neither field (stays invalid)."""
    old = data.get("reservation_date")
    if "reservation_month" in data or not isinstance(old, str):
        return data
    return {k: v for k, v in data.items() if k != "reservation_date"} | {
        "reservation_month": old[:7]
    }


class InterviewDoc(Doc):
    """`interviews/{id}`. `state`: created -> live -> ended|abandoned -> uploaded.
    `duration_s` and `live` are written by the voice relay; `reservation_month` is the UTC month key
    of the usage doc charged, which its one refund decrements."""

    uid: str
    scenario_id: str
    voice: str
    state: InterviewState = INTERVIEW_CREATED
    created_at: datetime = Field(default_factory=utcnow)
    reservation_month: str
    duration_s: float | None = None
    ended_at: datetime | None = None
    session_id: str | None = None  # set once, with the session, by `create_session_for_interview`
    # written by the voice relay only; never in any response
    resumption_handle: str | None = None
    disconnected_at: datetime | None = None
    seen_at: datetime | None = None  # last relay checkpoint (a live relay refreshes it ~10 s)
    live_at: datetime | None = None  # first created -> live transition (the sweep ceiling's start)
    conn_id: str | None = None  # connection lease: the newest relay connection owns the interview
    refunded: bool = False  # set with the settle transition: a refunded interview never links
    connects: int = 0  # relay connections that went live; capped by AI_MAX_CONNECTS
    client: ClientInfo = Field(default_factory=ClientInfo)  # web build / browser / recorder
    relay: RelayInfo | None = None  # relay build that last served it (written at connect)
    _backfilled: bool = PrivateAttr(default=False)  # month was derived on load; not yet stored

    @model_validator(mode="wrap")
    @classmethod
    def _fill_month(cls, data: Any, handler) -> "InterviewDoc":
        """Load a pre-Task-7 doc (see `backfill_reservation_month`), flagging it for write-back."""
        if not isinstance(data, dict):
            return handler(data)
        fixed = backfill_reservation_month(data)
        doc = handler(fixed)
        doc._backfilled = fixed is not data
        return doc


def interview_refundable(data: dict[str, Any], now: datetime, threshold_s: float) -> bool:
    """Refund rule for a settling interview: the best known elapsed time is under
    `threshold_s`. A still-connected relay's last checkpoint is aged by `now - seen_at`, so a stale
    `duration_s` cannot be used to dodge the charge. `created` (never live) is 0 s."""
    elapsed = float(data.get("duration_s") or 0.0)
    seen = data.get("seen_at")
    if seen is not None and data.get("disconnected_at") is None:
        elapsed += max(0.0, (now - seen).total_seconds())
    return elapsed < threshold_s


def create_interview(db: Db, uid: str, iid: str, doc: InterviewDoc) -> None:
    """Insert a fresh Firestore record with the caller as owner."""
    create_doc(db, paths.document(c.INTERVIEWS_COLLECTION, iid), doc.to_store(), uid)


def _persist_backfill(db: Db, uid: str, docs: list[InterviewDoc]) -> None:
    """Write the derived `reservation_month` back (and delete `reservation_date`) so an old doc is
    fixed from its first read on. Idempotent: a concurrent writer stores the same value."""
    for doc in docs:
        if doc._backfilled:
            update_interview(
                db, uid, doc.id,
                {"reservation_month": doc.reservation_month,
                 "reservation_date": firestore.DELETE_FIELD},
            )  # fmt: skip
            doc._backfilled = False


def get_interview(db: Db, uid: str, iid: str) -> InterviewDoc:
    """Read the Firestore record, treating another user's trial as missing."""
    doc = get_doc(db, paths.document(c.INTERVIEWS_COLLECTION, iid), InterviewDoc, uid)
    _persist_backfill(db, uid, [doc])
    return doc


def list_open_interviews(db: Db, uid: str) -> list[InterviewDoc]:
    """Find the caller's created and live trials for abandonment checks."""
    items = query(
        db,
        paths.collection(c.INTERVIEWS_COLLECTION),
        InterviewDoc,
        uid,
        where=(("state", "in", list(INTERVIEW_OPEN_STATES)),),
    ).items
    _persist_backfill(db, uid, items)
    return items


def update_interview(db: Db, uid: str, iid: str, fields: dict[str, Any]) -> None:
    """Patch the caller's Firestore record while keeping fields outside the patch."""
    update_doc(db, paths.document(c.INTERVIEWS_COLLECTION, iid), fields, uid)
