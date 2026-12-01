"""Key rotation uses the shared data clients and keeps other owners untouched."""

import threading
import uuid
from datetime import UTC, datetime

import pytest

from onolys_api.auth import api_keys
from onolys_api.auth import deps as auth_deps
from onolys_api.auth.api_keys import ApiKeyDoc
from onolys_api.auth.deps import revoke_active_api_keys, rotate_api_key
from onolys_api.data.store import ConflictError


def test_rotation_and_revoke_are_owner_scoped_and_atomic(db_factory, blobs):
    repo = db_factory(blobs)
    now = datetime.now(UTC)
    alice = ApiKeyDoc(uid="alice", hash="a" * 64, created=now)
    bob = ApiKeyDoc(uid="bob", hash="b" * 64, created=now)
    rotate_api_key(repo, "alice", "alice-old", alice, now)
    rotate_api_key(repo, "bob", "bob-key", bob, now)
    with pytest.raises(ConflictError):
        rotate_api_key(repo, "alice", "bob-key", alice, now)
    assert api_keys.lookup_api_key_for_auth(repo, "alice-old").revoked_at is None
    assert api_keys.lookup_api_key_for_auth(repo, "bob-key").uid == "bob"
    with pytest.raises(ValueError, match="uid"):
        rotate_api_key(repo, "alice", "foreign", bob, now)
    rotate_api_key(repo, "alice", "alice-new", alice, now)
    assert api_keys.lookup_api_key_for_auth(repo, "alice-old").revoked_at == now
    assert api_keys.active_api_key(repo, "alice").id == "alice-new"
    assert api_keys.active_api_key(repo, "bob").id == "bob-key"
    revoke_active_api_keys(repo, "alice", now)
    revoke_active_api_keys(repo, "alice", now)
    assert api_keys.active_api_key(repo, "alice") is None
    assert api_keys.active_api_key(repo, "bob").id == "bob-key"


def test_rotate_api_key_leaves_one_active_even_under_concurrency(db_factory, blobs):
    repo = db_factory(blobs)
    from concurrent.futures import ThreadPoolExecutor

    uid = "u-" + uuid.uuid4().hex
    now = datetime.now(UTC)

    barrier = threading.Barrier(2)

    def rotate(_):
        barrier.wait(timeout=30)
        kid = uuid.uuid4().hex[:8]
        auth_deps.rotate_api_key(repo, uid, kid, ApiKeyDoc(uid=uid, hash="h" * 64, created=now), now)
        return kid

    with ThreadPoolExecutor(2) as ex:
        kids = list(ex.map(rotate, range(2)))
    live = [k for k in kids if api_keys.lookup_api_key_for_auth(repo, k).revoked_at is None]
    assert len(live) == 1 and api_keys.active_api_key(repo, uid).id == live[0]
    auth_deps.revoke_active_api_keys(repo, uid, now)
    assert api_keys.active_api_key(repo, uid) is None


def test_api_keys_one_active_revoke_and_lookup(db_factory, blobs):
    repo = db_factory(blobs)
    uid = "u-" + uuid.uuid4().hex
    kid = uuid.uuid4().hex[:8]
    now = datetime.now(UTC)
    key = ApiKeyDoc(uid=uid, hash="h" * 64, created=now)
    rotate_api_key(repo, uid, kid, key, now)
    with pytest.raises(ConflictError):
        rotate_api_key(repo, uid, kid, key, now)
    assert api_keys.lookup_api_key_for_auth(repo, kid).uid == uid  # unscoped: auth bootstrap by key id
    assert api_keys.active_api_key(repo, uid).id == kid
    api_keys.mark_api_key_used(repo, uid, kid, now)
    assert api_keys.lookup_api_key_for_auth(repo, kid).last_used_at is not None
    revoke_active_api_keys(repo, uid, now)
    assert api_keys.active_api_key(repo, uid) is None
    assert api_keys.lookup_api_key_for_auth(repo, kid).revoked_at is not None
    assert api_keys.lookup_api_key_for_auth(repo, "nope") is None

