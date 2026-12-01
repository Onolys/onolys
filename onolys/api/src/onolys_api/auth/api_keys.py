"""API key documents (`api_keys/{keyid}`) and their named operations."""

from datetime import datetime

from pydantic import Field

from onolys_api import constants as c
from onolys_api.data import paths
from onolys_api.data.docs import top_ref
from onolys_api.data.models import Doc, utcnow
from onolys_api.data.store import (
    Db,
    query,
    update_doc,
)
from onolys_api.data.store import load as _load


class ApiKeyDoc(Doc):
    uid: str
    hash: str
    created: datetime = Field(default_factory=utcnow)
    revoked_at: datetime | None = None
    last_used_at: datetime | None = None


def lookup_api_key_for_auth(db: Db, keyid: str) -> ApiKeyDoc | None:
    snap = top_ref(db, c.API_KEYS_COLLECTION, keyid).get()
    return _load(ApiKeyDoc, snap) if snap.exists else None


def active_api_key(db: Db, uid: str) -> ApiKeyDoc | None:
    return next(
        iter(
            query(
                db,
                paths.collection(c.API_KEYS_COLLECTION),
                ApiKeyDoc,
                uid,
                where=(("revoked_at", "==", None),),
                limit=1,
            ).items
        ),
        None,
    )


def mark_api_key_used(db: Db, uid: str, keyid: str, at: datetime) -> None:
    update_doc(db, paths.document(c.API_KEYS_COLLECTION, keyid), {"last_used_at": at}, uid)
