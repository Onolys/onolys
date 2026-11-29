"""Key rotation uses the shared data clients and keeps other owners untouched."""

import threading
import uuid
from datetime import UTC, datetime

import pytest

from onolys_api.auth.deps import revoke_active_api_keys, rotate_api_key
from onolys_api.data.models import ApiKeyDoc
from onolys_api.repo.base import ConflictError


def test_rotation_and_revoke_are_owner_scoped_and_atomic(repo_factory, blobs):
    repo = repo_factory(blobs)
    now = datetime.now(UTC)
    alice = ApiKeyDoc(uid="alice", hash="a" * 64, created=now)
    bob = ApiKeyDoc(uid="bob", hash="b" * 64, created=now)
    rotate_api_key(repo._db, "alice", "alice-old", alice, now)
    rotate_api_key(repo._db, "bob", "bob-key", bob, now)
    with pytest.raises(ConflictError):
        rotate_api_key(repo._db, "alice", "bob-key", alice, now)
    assert repo.get_api_key("alice-old").revoked_at is None
    assert repo.get_api_key("bob-key").uid == "bob"
    with pytest.raises(ValueError, match="uid"):
        rotate_api_key(repo._db, "alice", "foreign", bob, now)
    rotate_api_key(repo._db, "alice", "alice-new", alice, now)
    assert repo.get_api_key("alice-old").revoked_at == now
    assert repo.active_api_key("alice").id == "alice-new"
    assert repo.active_api_key("bob").id == "bob-key"
    revoke_active_api_keys(repo._db, "alice", now)
    revoke_active_api_keys(repo._db, "alice", now)
    assert repo.active_api_key("alice") is None
    assert repo.active_api_key("bob").id == "bob-key"


def test_rotate_api_key_leaves_one_active_even_under_concurrency(repo_factory, blobs):
    repo = repo_factory(blobs)
    from concurrent.futures import ThreadPoolExecutor

    uid = "u-" + uuid.uuid4().hex
    now = datetime.now(UTC)

    barrier = threading.Barrier(2)

    def rotate(_):
        barrier.wait(timeout=30)
        kid = uuid.uuid4().hex[:8]
        repo.rotate_api_key(uid, kid, ApiKeyDoc(uid=uid, hash="h" * 64, created=now), now)
        return kid

    with ThreadPoolExecutor(2) as ex:
        kids = list(ex.map(rotate, range(2)))
    live = [k for k in kids if repo.get_api_key(k).revoked_at is None]
    assert len(live) == 1 and repo.active_api_key(uid).id == live[0]
    repo.revoke_active_api_keys(uid, now)
    assert repo.active_api_key(uid) is None


def test_api_keys_one_active_revoke_and_lookup(repo_factory, blobs):
    repo = repo_factory(blobs)
    uid = "u-" + uuid.uuid4().hex
    kid = uuid.uuid4().hex[:8]
    now = datetime.now(UTC)
    repo.create_api_key(uid, kid, ApiKeyDoc(uid=uid, hash="h" * 64, created=now))
    with pytest.raises(ConflictError):
        repo.create_api_key(uid, kid, ApiKeyDoc(uid=uid, hash="h" * 64, created=now))
    assert repo.get_api_key(kid).uid == uid  # unscoped: auth bootstrap by key id
    assert repo.active_api_key(uid).id == kid
    repo.mark_api_key_used(uid, kid, now)
    assert repo.get_api_key(kid).last_used_at is not None
    repo.revoke_api_key(uid, kid, now)
    assert repo.active_api_key(uid) is None
    assert repo.get_api_key(kid).revoked_at is not None
    assert repo.get_api_key("nope") is None

