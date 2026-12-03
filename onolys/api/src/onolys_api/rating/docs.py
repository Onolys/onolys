"""Rating documents (`ratings/{rating_id}`, `ratings/draft`) and their named operations."""

from datetime import datetime
from typing import Any

from google.cloud import firestore
from pydantic import Field

from onolys_api.external.firestore.doc import Doc, utcnow
from onolys_api.external.firestore.store import (
    Db,
    child_ref,
    optional_doc,
    query,
)
from onolys_api.sessions.docs import create_child, session_ref
from onolys_api.utils import constants as c
from onolys_api.utils import paths


class RatingDoc(Doc):
    """One final revision (`ratings/{rating_id}`). Firestore only."""

    card: dict[str, Any]
    no_rating: bool = False
    has_rating: bool = True
    schema_version: str = ""
    created_at: datetime = Field(default_factory=utcnow)


class RatingDraftDoc(Doc):
    """The single autosaved draft (`ratings/draft`), overwritten in place."""

    card: dict[str, Any]
    updated_at: datetime = Field(default_factory=utcnow)


def latest_rating(db: Db, uid: str, sid: str) -> RatingDoc | None:
    """Read the newest saved revision, omitting the autosave record."""
    page = query(
        db,
        paths.child_collection(sid, c.RATINGS_COLLECTION),
        RatingDoc,
        uid,
        order=(("created_at", firestore.Query.DESCENDING),),
        limit=1,
    )
    return next((doc for doc in page.items if doc.id != c.RATING_DRAFT_ID), None)


def put_rating_draft(db: Db, uid: str, sid: str, draft: RatingDraftDoc) -> None:
    """Replace the single autosave record after checking session ownership."""
    ref = child_ref(db, session_ref(db, uid, sid), c.RATINGS_COLLECTION, c.RATING_DRAFT_ID)
    create_child(db, uid, sid, ref, draft.to_store(), exclusive=False)


def get_rating_draft(db: Db, uid: str, sid: str) -> RatingDraftDoc | None:
    """Read the owner's autosave record, if one exists."""
    session_ref(db, uid, sid)
    return optional_doc(
        db, paths.child(sid, c.RATINGS_COLLECTION, c.RATING_DRAFT_ID), RatingDraftDoc, uid
    )
