"""Shared Firestore document ownership, writes, queries, and transaction execution."""

from __future__ import annotations

import base64
import json
from collections.abc import Callable
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from datetime import datetime
from typing import Any

from google.api_core.exceptions import Aborted, AlreadyExists, InvalidArgument
from google.api_core.exceptions import NotFound as GoogleNotFound
from google.api_core.retry import Retry
from google.cloud import firestore
from google.cloud.firestore_v1 import FieldFilter

from onolys_api.external.firestore.doc import Doc
from onolys_api.external.gcs.blobs import BlobStore
from onolys_api.utils import constants as c
from onolys_api.utils import paths
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import FIRESTORE_TRANSACTION_ATTEMPTS, SESSION_DELETING
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.errors import ApiError


class NotFoundError(ApiError):
    """Public 404 for a resource the caller cannot access or that is missing."""
    def __init__(self) -> None:
        code = ErrorCode.NOT_FOUND
        super().__init__(404, code.message, [{"code": code.code, "message": code.message}])


class ConflictError(ApiError):
    """Public 409 when a create tries to reuse an occupied document path."""
    def __init__(self) -> None:
        code = ErrorCode.CONFLICT
        super().__init__(409, code.message, [{"code": code.code, "message": code.message}])


@dataclass
class Page[T]:
    """A batch of results and an optional token for fetching the next batch."""
    items: list[T] = dataclass_field(default_factory=list)
    next_cursor: str | None = None


def make_firestore_client(settings: Settings) -> firestore.Client:
    """The SDK itself honors FIRESTORE_EMULATOR_HOST (credentials and project included)."""
    return firestore.Client(project=settings.gcp_project or None)


ASCENDING = firestore.Query.ASCENDING


def _transaction_aborted(error: Exception) -> bool:
    # The SDK wraps an exhausted commit's final Aborted in ValueError.
    """Recognize contention errors, including the one wrapped after commit retries run out."""
    return isinstance(error, Aborted) or (
        isinstance(error, ValueError) and isinstance(error.__cause__, Aborted)
    )


def in_transaction[T](client: firestore.Client | Db, fn: Callable[[firestore.Transaction], T]) -> T:
    """Commit the callback atomically, using the SDK's contention retries.

    Firestore retries aborted commits on the same transaction. An abort during begin or
    read, or an exhausted commit whose cause is Aborted, needs a fresh transaction,
    retried by google-api-core. Application errors propagate after the SDK rolls back.
    """

    client = client.client if isinstance(client, Db) else client

    @Retry(predicate=_transaction_aborted)
    def run() -> T:
        return firestore.transactional(fn)(
            client.transaction(max_attempts=FIRESTORE_TRANSACTION_ATTEMPTS)
        )

    return run()


@dataclass(frozen=True)
class Db:
    """The Firestore and blob clients shared by document operations."""

    client: firestore.Client
    blobs: BlobStore


def top_ref(db: Db, name: str, doc_id: str):
    """Point to an ID in a root collection without reading Firestore."""
    return db.client.document(paths.document(name, doc_id))


def child_ref(db: Db, parent, name: str, doc_id: str):
    """Point to an ID in a subcollection beneath the parent document."""
    return db.client.document(paths.document(name, doc_id, parent.path))


def load[M: Doc](model: type[M], snap) -> M:
    """Validate the snapshot fields after replacing any stored ID with the snapshot ID."""
    return model.model_validate({**(snap.to_dict() or {}), "id": snap.id})


def _require_uid(uid: str) -> None:
    """Treat a missing or invalid caller ID as a resource lookup failure."""
    if not isinstance(uid, str) or not uid:
        raise NotFoundError()


def uid_query(source, uid: str, *, where=()):
    """Narrow a Firestore source to the caller's records and apply any extra filters."""
    _require_uid(uid)
    for field, op, value in (("uid", "==", uid), *where):
        source = source.where(filter=FieldFilter(field, op, value))
    return source


def owned(ref, uid: str, missing_ok: bool = False, *, transaction=None):
    """Read an owned document, making missing and foreign documents indistinguishable."""
    _require_uid(uid)
    try:
        snap = ref.get(transaction=transaction)
    except InvalidArgument:
        raise NotFoundError() from None
    if not snap.exists:
        if missing_ok:
            return None
        raise NotFoundError()
    if (snap.to_dict() or {}).get("uid") != uid:
        raise NotFoundError()
    return snap


def _authorized(db: Db, path: str, uid: str, *, transaction=None, writing=False):
    """Check the path's owner. Refuse child writes while the parent session is being deleted."""
    _require_uid(uid)
    parts = path.split("/")
    if len(parts) > 2 and parts[0] == c.SESSIONS_COLLECTION:
        parent = owned(db.client.document(paths.session(parts[1])), uid, transaction=transaction)
        if writing and (parent.to_dict() or {}).get("state") == SESSION_DELETING:
            raise NotFoundError()
        return None
    if parts[0] == c.USERS_COLLECTION:
        if path != paths.document(c.USERS_COLLECTION, uid):
            raise NotFoundError()
        return None  # these documents are owned by their uid-bound path
    return owned(db.client.document(path), uid, transaction=transaction, missing_ok=True)


def get_doc[M: Doc](db: Db, path: str, model: type[M], uid: str, *, missing_ok=False) -> M | None:
    """Read an owned document; children inherit their parent session ownership."""
    snap = _authorized(db, path, uid)
    if snap is None:
        snap = db.client.document(path).get()
    if not snap.exists:
        if missing_ok:
            return None
        raise NotFoundError()
    data = snap.to_dict() or {}
    if data.get("uid", uid) != uid or ("uid" in model.model_fields and data.get("uid") != uid):
        raise NotFoundError()
    return load(model, snap)


def optional_doc(db: Db, path: str, model, uid: str):
    """Read an owned record and allow a missing record to come back as None."""
    return get_doc(db, path, model, uid, missing_ok=True)


def _write_doc(db: Db, path: str, data: dict[str, Any], uid: str, operation: str, merge=False):
    """Check ownership and apply the requested change in one transaction, mapping SDK errors."""
    _require_uid(uid)
    if "uid" in data and data["uid"] != uid:
        raise ValueError("document uid does not match the caller")
    ref = db.client.document(path)

    def write(txn):
        parts = path.split("/")
        existing = (
            None
            if operation == "create" and len(parts) == 2 and parts[0] != c.USERS_COLLECTION
            else _authorized(db, path, uid, transaction=txn, writing=True)
        )
        snap = existing if existing is not None else ref.get(transaction=txn)
        scoped = path == paths.document(c.USERS_COLLECTION, uid) or (
            len(path.split("/")) > 2 and path.split("/")[0] == c.SESSIONS_COLLECTION
        )
        if operation == "create" and snap.exists:
            raise ConflictError()
        if snap.exists and "uid" in (snap.to_dict() or {}) and snap.get("uid") != uid:
            raise NotFoundError()
        if not snap.exists and not scoped and data.get("uid") != uid:
            raise NotFoundError()
        if operation == "set" and not merge and not scoped and data.get("uid") != uid:
            raise ValueError("document uid does not match the caller")
        if operation == "update" and not snap.exists:
            raise NotFoundError()
        if operation == "set":
            txn.set(ref, data, merge=merge)
        elif operation == "create":
            txn.create(ref, data)
        else:
            txn.update(ref, data)

    try:
        in_transaction(db.client, write)
    except AlreadyExists:
        raise ConflictError() from None
    except GoogleNotFound:
        raise NotFoundError() from None


def set_doc(db: Db, path: str, data: dict[str, Any], uid: str, *, merge=False) -> None:
    """Set a document after checking its owner in the same transaction."""
    _write_doc(db, path, data, uid, "set", merge)


def update_doc(db: Db, path: str, fields: dict[str, Any], uid: str) -> None:
    """Update an existing document in place, without recreating a deleted document."""
    _write_doc(db, path, fields, uid, "update")


def create_doc(db: Db, path: str, data: dict[str, Any], uid: str) -> None:
    """Create a document exclusively, checking session ownership for children."""
    _write_doc(db, path, data, uid, "create")


def get_unowned_doc[M: Doc](db: Db, path: str, model: type[M]) -> M:
    """Read an eval document without checking an owner."""
    snap = db.client.document(path).get()
    if not snap.exists:
        raise NotFoundError()
    return load(model, snap)


def set_unowned_doc(db: Db, path: str, data: dict[str, Any], *, merge=False) -> None:
    """Set an eval document without checking an owner."""
    db.client.document(path).set(data, merge=merge)


def update_unowned_doc(db: Db, path: str, fields: dict[str, Any]) -> None:
    """Patch an eval record without an owner check. Report a missing record as a 404."""
    try:
        db.client.document(path).update(fields)
    except GoogleNotFound:
        raise NotFoundError() from None


def _query_source(db: Db, collection: str, *, where=(), order=(), projection=None, group=False):
    """Build a collection or collection-group search with filters, ordering, and selected fields."""
    source = db.client.collection_group(collection) if group else db.client.collection(collection)
    for field, op, value in where:
        source = source.where(filter=FieldFilter(field, op, value))
    for field, direction in order:
        source = source.order_by(field, direction=direction)
    return source.select(projection) if projection is not None else source


def query[M: Doc](db: Db, collection: str, model: type[M], uid: str, **kwargs) -> Page[M]:
    """Fetch records for the caller. Ownerless children inherit the parent session's owner."""
    _require_uid(uid)
    parts = collection.split("/")
    if len(parts) > 1 and parts[0] == c.SESSIONS_COLLECTION:
        _authorized(db, f"{collection}/_", uid)
        if "uid" not in model.model_fields:
            return query_unowned(db, collection, model, **kwargs)
    where = (("uid", "==", uid), *kwargs.pop("where", ()))
    return query_unowned(db, collection, model, where=where, **kwargs)


def query_unowned[M: Doc](
    db: Db,
    collection: str,
    model: type[M],
    *,
    where=(),
    order=(),
    limit=None,
    cursor=None,
    projection=None,
    group=False,
    visible=None,
    transaction=None,
) -> Page[M]:
    """Query across owners for eval or an explicitly named maintenance sweep."""
    # Firestore implicitly orders equal values by document name. Make that existing
    # tie-breaker explicit when emitting a stable cursor.
    if limit is not None and not any(field == "__name__" for field, _ in order):
        direction = order[-1][1] if order else firestore.Query.ASCENDING
        order = (*order, ("__name__", direction))
    source = _query_source(
        db, collection, where=where, order=order, projection=projection, group=group
    )
    after = (
        _decode_page_cursor(db, cursor, collection, order) if isinstance(cursor, str) else cursor
    )
    if limit is not None and limit <= 0:
        return Page()
    if limit is None:
        source = source.start_after(after) if after is not None else source
        docs = (load(model, snap) for snap in source.stream(transaction=transaction))
        return Page([doc for doc in docs if visible is None or visible(doc)])
    items = []
    snapshots = []
    while len(items) <= limit:
        page = list(
            (source.start_after(after) if after is not None else source)
            .limit(limit + 1)
            .stream(transaction=transaction)
        )
        for snap in page:
            after = snap
            doc = load(model, snap)
            if visible is None or visible(doc):
                items.append(doc)
                snapshots.append(snap)
                if len(items) > limit:
                    break
        if len(page) < limit + 1:
            break
    more = len(items) > limit
    next_cursor = _encode_page_cursor(snapshots[limit - 1], order) if more and limit else None
    return Page(items[:limit], next_cursor)


def _encode_page_cursor(snap, order) -> str:
    """Turn the last snapshot's sort values into a URL-safe continuation token."""
    if [field for field, _ in order] == ["created_at", "__name__"]:
        raw = f"{snap.get('created_at').isoformat()}|{snap.id}"
    else:
        fields = [field for field, _ in order] or ["__name__"]
        values = {}
        for field in fields:
            value = snap.reference if field == "__name__" else snap.get(field)
            if isinstance(value, datetime):
                value = {"timestamp": value.isoformat()}
            elif isinstance(value, firestore.DocumentReference):
                value = {"reference": value.path}
            values[field] = value
        raw = json.dumps(values)
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def _decode_page_cursor(db: Db, cursor: str, collection: str, order):
    """Restore Firestore sort values from a continuation token. Reject invalid tokens with a 404."""
    try:
        raw = base64.b64decode(
            (cursor + "=" * (-len(cursor) % 4)).replace("-", "+").replace("_", "/"), validate=True
        ).decode()
        if [field for field, _ in order] == ["created_at", "__name__"]:
            stamp, sep, doc_id = raw.partition("|")
            created_at = datetime.fromisoformat(stamp)
            if not sep or not doc_id or created_at.tzinfo is None:
                raise ValueError()
            return {
                "created_at": created_at,
                "__name__": db.client.document(paths.document(collection, doc_id)),
            }
        values = json.loads(raw)
        expected = {field for field, _ in order} or {"__name__"}
        if not isinstance(values, dict) or set(values) != expected:
            raise ValueError()
        for field, value in values.items():
            if isinstance(value, dict):
                if set(value) == {"timestamp"}:
                    values[field] = datetime.fromisoformat(value["timestamp"])
                elif set(value) == {"reference"}:
                    values[field] = db.client.document(value["reference"])
                else:
                    raise ValueError()
        return values
    except (ValueError, TypeError):
        raise NotFoundError() from None
