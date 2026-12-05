"""User quota and daily usage documents and their operations."""

from datetime import datetime
from typing import Any

from pydantic import Field

from onolys_api.external.firestore.doc import Doc, utcnow
from onolys_api.external.firestore.store import (
    ConflictError,
    Db,
    create_doc,
    get_doc,
    optional_doc,
)
from onolys_api.utils import constants as c
from onolys_api.utils import paths


class UserDoc(Doc):
    """Account-level quota overrides and the count of occupied evaluation slots."""
    created_at: datetime = Field(default_factory=utcnow)
    # Raw console values: any shape loads (never a 500); `effective_cap` validates.
    limits: Any = None  # {eval|interview: {day|month: int}}
    max_active_runs: int | None = None  # per-user override of MAX_ACTIVE_RUNS
    active_runs: int = 0  # runs reserved and not yet released (concurrent-run limit)


class UsageDoc(Doc):
    """Per-owner UTC-day counters for coding, interviews and short-interview refunds."""
    uid: str = ""
    date: str = ""  # UTC day key (old day-cap code, deleted in Task 8)
    month: str = ""  # UTC month key `YYYY-MM` of the monthly doc
    runs: int = 0  # eval count (the stored field name)
    interviews: int = 0  # absent until the first interview of the day (eval writes create the doc)
    interview_refunds: int = 0  # short-interview refunds given this day (capped)


def get_user(db: Db, uid: str) -> UserDoc | None:
    """Read quota settings and counters for an account, if initialized."""
    return optional_doc(db, paths.document(c.USERS_COLLECTION, uid), UserDoc, uid)


def ensure_user(db: Db, uid: str) -> UserDoc:
    """Initialize default quota settings once or read the record another request created."""
    doc = UserDoc(id=uid)
    try:
        create_doc(db, paths.document(c.USERS_COLLECTION, uid), doc.to_store(), uid)
        return doc
    except ConflictError:
        return get_doc(db, paths.document(c.USERS_COLLECTION, uid), UserDoc, uid)


def get_usage(db: Db, uid: str, date: str) -> UsageDoc:
    """Read the owner's counters for that UTC day, falling back to zero before the first charge."""
    return optional_doc(db, paths.usage(uid, date), UsageDoc, uid) or UsageDoc(uid=uid, date=date)


def get_usage_month(db: Db, uid: str, month: str) -> UsageDoc:
    """Read the owner's counters for that UTC month; zero before the first charge."""
    return optional_doc(db, paths.usage_month(uid, month), UsageDoc, uid) or UsageDoc(
        uid=uid, month=month
    )
