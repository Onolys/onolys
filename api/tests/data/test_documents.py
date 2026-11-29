"""Shared document operations enforce ownership and use Firestore write semantics."""

import pytest

from onolys_api.constants import (
    API_KEYS_COLLECTION,
    INTERVIEWS_COLLECTION,
    SESSION_STATUS_COLLECTION,
    SESSIONS_COLLECTION,
    USAGE_COLLECTION,
)
from onolys_api.data.local_blobs import LocalBlobStore
from onolys_api.data.models import Doc
from onolys_api.data.store import (
    Db,
    create_doc,
    get_doc,
    get_unowned_doc,
    query,
    query_unowned,
    set_doc,
    update_doc,
)
from onolys_api.repo.base import ConflictError, NotFoundError


@pytest.fixture
def db(firestore_client, tmp_path):
    return Db(firestore_client, LocalBlobStore(tmp_path))


@pytest.mark.parametrize(
    "collection",
    [
        SESSIONS_COLLECTION,
        SESSION_STATUS_COLLECTION,
        INTERVIEWS_COLLECTION,
        API_KEYS_COLLECTION,
        USAGE_COLLECTION,
    ],
)
@pytest.mark.parametrize("owner", ["foreign", None])
def test_owned_crud_rejects_foreign_or_missing_uid(db, collection, owner):
    path = f"{collection}/example"
    db.client.document(path).set({} if owner is None else {"uid": owner})
    for operation in [
        lambda: get_doc(db, path, Doc, "caller"),
        lambda: set_doc(db, path, {"uid": "caller"}, "caller"),
        lambda: update_doc(db, path, {"value": 2}, "caller"),
    ]:
        with pytest.raises(NotFoundError):
            operation()
    assert not query(db, collection, Doc, "caller").items


def test_create_conflict_and_explicit_unowned_read(db):
    create_doc(db, "examples/one", {"uid": "owner"}, "owner")
    with pytest.raises(ConflictError):
        create_doc(db, "examples/one", {"uid": "owner"}, "owner")
    assert get_unowned_doc(db, "examples/one", Doc).id == "one"
    assert [d.id for d in query_unowned(db, "examples", Doc).items] == ["one"]


def test_child_writes_require_live_parent_and_update_does_not_resurrect(db):
    parent = db.client.document("sessions/session")
    parent.set({"uid": "owner", "state": "deleting"})
    with pytest.raises(NotFoundError):
        set_doc(db, "sessions/session/ratings/draft", {}, "owner")
    parent.update({"state": "awaiting_input"})
    set_doc(db, "sessions/session/ratings/draft", {"value": 1}, "owner")
    parent.delete()
    with pytest.raises(NotFoundError):
        update_doc(db, "sessions/session/ratings/draft", {"value": 2}, "owner")
    with pytest.raises(NotFoundError):
        update_doc(db, "examples/absent", {"value": 2}, "owner")
    assert not db.client.document("examples/absent").get().exists


@pytest.mark.parametrize("collection", ["recordings", "transcripts", "ratings", "runs", "reports"])
@pytest.mark.parametrize("parent_uid", ["foreign", None])
def test_children_without_owner_fields_require_owned_parent(db, collection, parent_uid):
    db.client.document("sessions/session").set({} if parent_uid is None else {"uid": parent_uid})
    path = f"sessions/session/{collection}/example"
    db.client.document(path).set({"value": 1})
    for operation in [
        lambda: get_doc(db, path, Doc, "caller"),
        lambda: set_doc(db, path, {"value": 2}, "caller"),
        lambda: update_doc(db, path, {"value": 2}, "caller"),
        lambda: query(db, f"sessions/session/{collection}", Doc, "caller"),
    ]:
        with pytest.raises(NotFoundError):
            operation()


def test_create_existing_foreign_document_is_conflict(db):
    db.client.document("examples/one").set({"uid": "foreign"})
    with pytest.raises(ConflictError):
        create_doc(db, "examples/one", {"uid": "caller"}, "caller")


def test_owned_query_pages_keep_position_after_document_deletion(db):
    for name in ["a", "b", "c"]:
        db.client.document(f"examples/{name}").set({"uid": "owner"})
    first = query(db, "examples", Doc, "owner", limit=1)
    assert [doc.id for doc in first.items] == ["a"]
    db.client.document("examples/a").delete()
    second = query(db, "examples", Doc, "owner", limit=1, cursor=first.next_cursor)
    assert [doc.id for doc in second.items] == ["b"]
    assert second.next_cursor


@pytest.mark.parametrize("operation", [create_doc, set_doc])
def test_missing_user_document_still_requires_matching_path_uid(db, operation):
    with pytest.raises(NotFoundError):
        operation(db, "users/foreign", {"uid": "caller"}, "caller")
    assert not db.client.document("users/foreign").get().exists


def test_query_visibility_applies_without_page_limit(db):
    for name in ["a", "b"]:
        db.client.document(f"examples/{name}").set({"uid": "owner"})
    assert [
        doc.id
        for doc in query(db, "examples", Doc, "owner", visible=lambda doc: doc.id == "b").items
    ] == ["b"]


def test_unowned_writes_are_explicit_and_do_not_require_uid(db):
    from onolys_api.data.store import set_unowned_doc, update_unowned_doc

    set_unowned_doc(db, "examples/eval", {"value": 1})
    update_unowned_doc(db, "examples/eval", {"value": 2})
    assert db.client.document("examples/eval").get().to_dict() == {"value": 2}
    with pytest.raises(NotFoundError):
        get_doc(db, "examples/eval", Doc, "caller")


def test_transaction_accepts_shared_db_handle(db):
    from onolys_api.data.store import in_transaction

    ref = db.client.document("examples/handle")
    in_transaction(db, lambda transaction: transaction.set(ref, {"value": 1}))
    assert ref.get().get("value") == 1


def test_named_idempotency_read_accepts_uid_bound_document_without_uid(db):
    from onolys_api.data import docs, paths

    db.client.document(paths.idempotency("owner", "key")).set({"body_hash": "hash", "response": {}})
    assert docs.get_idempotency(db, "owner", "key").body_hash == "hash"
    assert docs.get_idempotency(db, "foreign", "key") is None


@pytest.mark.parametrize("uid", [None, "", False, 1, {}])
def test_owned_operations_reject_invalid_caller_uid(db, uid):
    db.client.document("examples/null-owner").set({"uid": None})
    for operation in [
        lambda: get_doc(db, "examples/null-owner", Doc, uid),
        lambda: set_doc(db, "examples/null-owner", {"uid": uid}, uid),
        lambda: update_doc(db, "examples/null-owner", {"value": 2}, uid),
        lambda: create_doc(db, "examples/new", {"uid": uid}, uid),
        lambda: query(db, "examples", Doc, uid),
    ]:
        with pytest.raises(NotFoundError):
            operation()
