"""Bounded stale candidates and persisted active-user scan cursors."""

from datetime import datetime

from onolys_api import constants as c
from onolys_api.data import paths
from onolys_api.data.models import SessionDoc, UserDoc
from onolys_api.data.store import (
    ASCENDING,
    Db,
    in_transaction,
    query_unowned,  # noqa: TID251 — bounded cross-user sweep is deliberately ownerless.
)


def active_cursor(data: dict) -> tuple[int, str] | None:
    """An absent or legacy/malformed checkpoint restarts the bounded scan safely."""
    count, uid = data.get("active_runs"), data.get("uid")
    if type(count) is int and count > 0 and isinstance(uid, str) and uid and "/" not in uid:
        return count, uid
    return None


def list_sessions_stuck(db: Db, state: str, before: datetime, limit: int) -> list[SessionDoc]:
    return query_unowned(
        db,
        paths.collection(c.SESSIONS_COLLECTION),
        SessionDoc,
        where=(("state", "==", state), ("stage_started_at", "<", before)),
        order=(("stage_started_at", ASCENDING),),
        limit=limit,
    ).items


def list_uids_with_active_runs(db: Db, limit: int) -> list[str]:
    """Rotate a bounded user page, retaining its full sort key after repair or deletion."""
    if limit <= 0:
        return []
    checkpoint = db.client.document(paths.active_scan())

    def txn_fn(txn) -> list[str]:
        cursor = active_cursor(checkpoint.get(transaction=txn).to_dict() or {})
        after = None
        if cursor is not None:
            count, uid = cursor
            after = {
                "active_runs": count,
                "__name__": db.client.document(paths.document(c.USERS_COLLECTION, uid)),
            }
        options = dict(
            where=(("active_runs", ">", 0),),
            order=(
                ("active_runs", ASCENDING),
                ("__name__", ASCENDING),
            ),
            limit=limit,
            projection=("active_runs",),
            transaction=txn,
        )
        page = query_unowned(
            db, paths.collection(c.USERS_COLLECTION), UserDoc, cursor=after, **options
        ).items
        if not page and cursor is not None:
            page = query_unowned(db, paths.collection(c.USERS_COLLECTION), UserDoc, **options).items
        if page:
            last = page[-1]
            txn.set(checkpoint, {"active_runs": last.active_runs, "uid": last.id})
        return [user.id for user in page]

    return in_transaction(db, txn_fn)
