"""FlagService against the Firestore emulator: precedence, normalization, cache and failures."""

import json
import logging
from datetime import UTC, datetime, timedelta

import pytest
from google.cloud.firestore_v1.document import DocumentReference
from helpers.logging import Capture

from onolys_api.flags.models import MeFlags
from onolys_api.flags.service import FlagService
from onolys_api.utils import constants as c

FLAG = "ai_interview"
EMAIL = "dr@x.org"
OTHER = "someone@else.org"


class Clock:
    """A settable clock handed to the service so the cache TTL needs no real waiting."""

    def __init__(self) -> None:
        self.now = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
        self._jump: tuple[int, float] | None = None

    def __call__(self) -> datetime:
        now = self.now
        if self._jump is not None:
            calls, seconds = self._jump
            self._jump = None if calls == 1 else (calls - 1, seconds)
            if calls == 1:
                self.advance(seconds)  # later readings see the jump, this one does not
        return now

    def jump_after_calls(self, calls: int, seconds: float) -> None:
        """Advance the clock by `seconds` right after the `calls`-th reading from now."""
        self._jump = (calls, seconds)

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def db(blobs, db_factory):
    """A database with no flag docs: the emulator fixture seeds them, these tests start empty."""
    db = db_factory(blobs)
    for name in c.FLAG_NAMES:
        db.client.collection(c.FEATURE_FLAGS_COLLECTION).document(name).delete()
    return db


@pytest.fixture
def flags(db, clock):
    return FlagService(db, c.FLAG_CACHE_TTL_S, clock)


@pytest.fixture
def cap():
    h = Capture()
    root = logging.getLogger()
    old = root.level
    root.addHandler(h)
    root.setLevel(logging.INFO)
    yield h
    root.removeHandler(h)
    root.setLevel(old)


def put(db, data, name=FLAG):
    # Build the ref directly: `collection(...).document(...)` calls `client.document`, which the
    # read spies below watch, so a write made mid-test would be counted as a read.
    DocumentReference(c.FEATURE_FLAGS_COLLECTION, name, client=db.client).set(data)


def count_reads(db, monkeypatch):
    """Spy on the real client: count document lookups and still hit the emulator."""
    calls = []
    real = db.client.document

    def document(path, *rest):
        calls.append(path)
        return real(path, *rest)

    monkeypatch.setattr(db.client, "document", document)
    return calls


# (stored doc or None for no doc, email, expected). Every flag is off unless its doc says so.
PRECEDENCE = [
    pytest.param(None, EMAIL, False, id="no-doc-is-off"),
    pytest.param({}, EMAIL, False, id="empty-doc-is-off"),
    pytest.param({"enabled": False}, EMAIL, False, id="enabled-false-is-off"),
    pytest.param({"enabled": "yes"}, EMAIL, False, id="wrong-typed-enabled-is-off"),
    pytest.param({"memberOf": [EMAIL]}, EMAIL, False, id="member-of-without-enabled-is-off"),
    pytest.param({"enabled": False, "memberOf": [EMAIL]}, EMAIL, False, id="enabled-false-ignores-member-of"),
    pytest.param({"users_on": [EMAIL]}, EMAIL, False, id="legacy-users-on-only-is-off"),
    pytest.param({"users_off": [OTHER]}, EMAIL, False, id="legacy-users-off-only-is-off"),
    pytest.param({"enabled": True}, EMAIL, True, id="enabled-no-member-of-on-for-all"),
    pytest.param({"enabled": True}, None, True, id="enabled-no-member-of-on-without-email"),
    pytest.param({"enabled": True, "memberOf": []}, EMAIL, True, id="enabled-empty-member-of-on"),
    pytest.param({"enabled": True, "memberOf": []}, None, True, id="enabled-empty-member-of-no-email"),
    pytest.param({"enabled": True, "memberOf": 5}, EMAIL, True, id="non-list-member-of-is-empty"),
    pytest.param({"enabled": True, "users_off": [EMAIL]}, EMAIL, True, id="legacy-users-off-ignored"),
    pytest.param({"enabled": True, "memberOf": [EMAIL]}, EMAIL, True, id="listed-on"),
    pytest.param({"enabled": True, "memberOf": ["  Dr@X.org "]}, EMAIL, True, id="hand-typed-case"),
    pytest.param({"enabled": True, "memberOf": [EMAIL]}, "DR@X.ORG", True, id="caller-case"),
    pytest.param({"enabled": True, "memberOf": [OTHER]}, EMAIL, False, id="unlisted-off"),
    pytest.param({"enabled": True, "memberOf": [EMAIL]}, None, False, id="listed-no-email-off"),
    pytest.param({"enabled": True, "memberOf": [5, EMAIL]}, EMAIL, True, id="non-string-entry-ignored"),
]  # fmt: skip


@pytest.mark.parametrize(("stored", "email", "expected"), PRECEDENCE)
def test_precedence(flags, db, stored, email, expected):
    if stored is not None:
        put(db, stored)
    assert flags.evaluate(FLAG, email) is expected


def test_unknown_flag_raises_key_error(flags):
    with pytest.raises(KeyError):
        flags.evaluate("no_such_flag", EMAIL)


def test_resolve_all_has_every_registered_flag(flags, db):
    put(db, {"enabled": True})
    assert flags.resolve_all(EMAIL) == {"ai_interview": True, "app_access": False, "coding_miti": False}
    assert flags.resolve_all(EMAIL).keys() == set(c.FLAG_NAMES)


def test_me_flags_fields_match_the_registry():
    assert MeFlags.model_fields.keys() == set(c.FLAG_NAMES)
    assert set(c.FLAG_NAMES) == set(c.get_args(c.FlagName))


def test_one_read_within_the_ttl_and_one_more_after(flags, db, clock, monkeypatch):
    put(db, {"enabled": False})
    reads = count_reads(db, monkeypatch)
    for _ in range(3):
        assert flags.evaluate(FLAG, EMAIL) is False
    clock.advance(c.FLAG_CACHE_TTL_S - 1)
    assert flags.evaluate(FLAG, EMAIL) is False
    assert len(reads) == 1

    put(db, {"enabled": True})
    assert flags.evaluate(FLAG, EMAIL) is False  # still the cached doc
    clock.advance(2)
    assert flags.evaluate(FLAG, EMAIL) is True
    assert len(reads) == 2


def test_entry_expiring_between_cache_checks_does_not_raise(flags, db, clock):
    put(db, {"enabled": False})
    assert flags.evaluate(FLAG, EMAIL) is False
    # The TTL cache reads the clock once per check; expire the entry after the first reading.
    clock.jump_after_calls(1, c.FLAG_CACHE_TTL_S + 1)
    put(db, {"enabled": True})
    assert flags.evaluate(FLAG, EMAIL) in (True, False)  # no KeyError, so no 500


def test_a_missing_doc_is_cached_too(flags, db, clock, monkeypatch):
    reads = count_reads(db, monkeypatch)
    for _ in range(3):
        assert flags.evaluate(FLAG, EMAIL) is False
    assert len(reads) == 1
    put(db, {"enabled": True})
    assert flags.evaluate(FLAG, EMAIL) is False
    clock.advance(c.FLAG_CACHE_TTL_S + 1)
    assert flags.evaluate(FLAG, EMAIL) is True


def test_read_error_reads_as_off_logs_flag_only_and_is_cached(flags, db, cap, monkeypatch):
    put(db, {"enabled": True})
    attempts = []

    def boom(path, *rest):
        attempts.append(path)
        raise RuntimeError(f"firestore down for {EMAIL}")

    monkeypatch.setattr(db.client, "document", boom)
    assert flags.evaluate(FLAG, EMAIL) is False
    assert flags.evaluate(FLAG, EMAIL) is False
    assert len(attempts) == 1
    [line] = [d for d in cap.out if d.get("event") == "flag_read_failed"]
    assert line["flag"] == FLAG and line["severity"] == "WARNING"
    assert EMAIL not in json.dumps(cap.out)
