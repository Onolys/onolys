"""The one-open-interview rule: each live interview costs money, so a user has at most one."""

from onolys_api.external.firestore.store import Db, uid_query
from onolys_api.utils import constants as c
from onolys_api.utils import paths


def open_interview_exists(db: Db, txn, uid: str) -> bool:
    """Whether the caller has an interview in an open state (`created` or `live`), read inside
    `txn`. A read: call it before the transaction's first write."""
    open_q = uid_query(
        db.client.collection(paths.collection(c.INTERVIEWS_COLLECTION)),
        uid,
        where=(("state", "in", list(c.INTERVIEW_OPEN_STATES)),),
    )
    return any(True for _ in open_q.get(transaction=txn))
