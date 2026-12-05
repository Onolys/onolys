"""Interview documents (`interviews/{id}`) and their named operations."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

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


def get_interview(db: Db, uid: str, iid: str) -> InterviewDoc:
    """Read the Firestore record, treating another user's trial as missing."""
    return get_doc(db, paths.document(c.INTERVIEWS_COLLECTION, iid), InterviewDoc, uid)


def list_open_interviews(db: Db, uid: str) -> list[InterviewDoc]:
    """Find the caller's created and live trials for abandonment checks."""
    return query(
        db,
        paths.collection(c.INTERVIEWS_COLLECTION),
        InterviewDoc,
        uid,
        where=(("state", "in", list(INTERVIEW_OPEN_STATES)),),
    ).items


def update_interview(db: Db, uid: str, iid: str, fields: dict[str, Any]) -> None:
    """Patch the caller's Firestore record while keeping fields outside the patch."""
    update_doc(db, paths.document(c.INTERVIEWS_COLLECTION, iid), fields, uid)
