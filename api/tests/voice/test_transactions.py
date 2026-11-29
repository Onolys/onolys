"""Practice interview ownership, atomic transitions and usage reservations."""

import threading
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from onolys_api.data.models import InterviewDoc, RatingDraftDoc, SessionDoc, SessionStatusDoc
from onolys_api.repo.base import ConflictError, NotFoundError


@pytest.fixture
def repo(blobs, repo_factory):
    return repo_factory(blobs)


def _iv(uid="alice", state="created", **kw):
    return InterviewDoc(
        uid=uid, scenario_id="s1", voice="Kore", state=state, reservation_date="2026-11-21", **kw
    )


def test_interview_create_get_owner_only(repo):
    alice, bob, nobody = (f"{n}-{uuid.uuid4().hex[:8]}" for n in ("alice", "bob", "nobody"))
    i1, i2, a1, a2, a3, b1 = (uuid.uuid4().hex for _ in range(6))
    repo.create_interview(alice, i1, _iv(alice))
    got = repo.get_interview(alice, i1)
    assert (got.id, got.uid, got.state, got.voice, got.duration_s) == (
        i1, alice, "created", "Kore", None,
    )  # fmt: skip
    with pytest.raises(ConflictError):
        repo.create_interview(alice, i1, _iv(alice))
    with pytest.raises(NotFoundError):
        repo.get_interview(bob, i1)  # foreign id looks like a missing one
    with pytest.raises(NotFoundError):
        repo.get_interview(alice, "nope")
    with pytest.raises(ValueError):
        repo.create_interview(bob, i2, _iv(alice))


def test_interview_update_if_conn_writes_only_for_the_lease_holder(repo):
    alice, bob = (f"{n}-{uuid.uuid4().hex[:8]}" for n in ("alice", "bob"))
    i1 = uuid.uuid4().hex
    repo.create_interview(alice, i1, _iv(alice, state="live", conn_id="c1", duration_s=5.0))
    assert repo.update_interview_if_conn(alice, i1, "c2", {"duration_s": 99.0}) is False
    assert repo.get_interview(alice, i1).duration_s == 5.0  # a stale connection wrote nothing
    assert repo.update_interview_if_conn(alice, i1, "c1", {"duration_s": 9.0}) is True
    got = repo.get_interview(alice, i1)
    assert (got.duration_s, got.conn_id, got.state) == (9.0, "c1", "live")  # merge, not replace
    with pytest.raises(NotFoundError):
        repo.update_interview_if_conn(bob, i1, "c1", {"duration_s": 1.0})  # foreign id
    with pytest.raises(NotFoundError):
        repo.update_interview_if_conn(alice, "nope", "c1", {"duration_s": 1.0})


def test_interview_list_open_is_uid_scoped_and_state_filtered(repo):
    alice, bob, nobody = (f"{n}-{uuid.uuid4().hex[:8]}" for n in ("alice", "bob", "nobody"))
    i1, i2, a1, a2, a3, b1 = (uuid.uuid4().hex for _ in range(6))
    repo.create_interview(alice, a1, _iv(alice))
    repo.create_interview(alice, a2, _iv(alice, state="live"))
    repo.create_interview(alice, a3, _iv(alice, state="ended"))
    repo.create_interview(bob, b1, _iv(bob))
    assert sorted(d.id for d in repo.list_open_interviews(alice)) == sorted([a1, a2])
    assert repo.list_open_interviews(nobody) == []


def test_interview_transition_settles_once_and_guards_owner(repo):
    alice, bob, nobody = (f"{n}-{uuid.uuid4().hex[:8]}" for n in ("alice", "bob", "nobody"))
    i1, i2, a1, a2, a3, b1 = (uuid.uuid4().hex for _ in range(6))
    repo.create_interview(alice, i1, _iv(alice))
    repo.update_interview(alice, i1, {"state": "live", "duration_s": 42.0})
    at = datetime(2026, 11, 21, 12, 0, tzinfo=UTC)
    won = repo.transition_interview(alice, i1, ("created", "live"), "ended", {"ended_at": at})
    assert won is not None and (won.state, won.duration_s, won.ended_at) == ("ended", 42.0, at)
    assert repo.transition_interview(alice, i1, ("created", "live"), "abandoned") is None
    assert repo.get_interview(alice, i1).state == "ended"
    up = repo.transition_interview(alice, i1, ("ended", "abandoned"), "uploaded")
    assert up is not None and up.state == "uploaded"
    with pytest.raises(NotFoundError):
        repo.transition_interview(bob, i1, ("uploaded",), "ended")
    with pytest.raises(NotFoundError):
        repo.update_interview(bob, i1, {"duration_s": 1.0})


def test_interview_transition_stores_refunded_and_blocks_linking(repo):
    alice = f"alice-{uuid.uuid4().hex[:8]}"
    short, long_, stale = (uuid.uuid4().hex for _ in range(3))
    t0 = datetime(2026, 11, 21, 12, 0, tzinfo=UTC)
    repo.create_interview(alice, short, _iv(alice))  # never live: 0 s
    repo.create_interview(
        alice, long_, _iv(alice, state="live", duration_s=40.0, disconnected_at=t0)
    )
    repo.create_interview(alice, stale, _iv(alice, state="live", duration_s=20.0, seen_at=t0))
    now = t0 + timedelta(seconds=15)
    rule = (now, 30.0)
    assert repo.transition_interview(
        alice, short, ("created", "live"), "ended", None, rule
    ).refunded
    assert not repo.transition_interview(
        alice, long_, ("created", "live"), "ended", None, rule
    ).refunded
    # connected relay: 20 s recorded + 15 s since the last checkpoint = 35 s -> not refunded
    assert not repo.transition_interview(
        alice, stale, ("created", "live"), "ended", None, rule
    ).refunded
    assert repo.get_interview(alice, short).refunded is True

    def link(interview, sid):
        return repo.create_session_for_interview(
            alice, interview, sid, SessionDoc(uid=alice, interview_id=interview),
            SessionStatusDoc(uid=alice), RatingDraftDoc(card={}),
        )  # fmt: skip

    assert link(short, uuid.uuid4().hex) == "refunded"
    assert link(long_, uuid.uuid4().hex) == "linked"


def test_create_session_for_interview_links_atomically_once(repo):
    alice, bob = (f"{n}-{uuid.uuid4().hex[:8]}" for n in ("alice", "bob"))
    iid, sid, sid2, early = (uuid.uuid4().hex for _ in range(4))
    repo.create_interview(alice, iid, _iv(alice, state="ended"))
    repo.create_interview(alice, early, _iv(alice, state="live"))

    def link(uid, interview, session_id):
        return repo.create_session_for_interview(
            uid, interview, session_id,
            SessionDoc(uid=uid, interview_id=interview), SessionStatusDoc(uid=uid),
            RatingDraftDoc(card={"change_goal": "g"}),
        )  # fmt: skip

    with pytest.raises(NotFoundError):
        link(bob, iid, sid)  # foreign interview
    assert link(alice, early, sid) == "not_ended"
    with pytest.raises(NotFoundError):
        repo.get_session(alice, sid)  # nothing was written
    assert link(alice, iid, sid) == "linked"
    assert repo.get_interview(alice, iid).session_id == sid
    assert repo.get_session(alice, sid).interview_id == iid
    assert repo.get_rating_draft(alice, sid).card == {"change_goal": "g"}
    assert link(alice, iid, sid2) == "already_linked"
    with pytest.raises(NotFoundError):
        repo.get_session(alice, sid2)


def test_concurrent_interview_creates_reserve_exactly_once(repo):
    from concurrent.futures import ThreadPoolExecutor

    from onolys_api.usage.limits import LimitDefaults

    alice = f"alice-{uuid.uuid4().hex[:8]}"
    d = LimitDefaults(10, 5)
    day = "2026-11-21"

    barrier = threading.Barrier(2)

    def go(_):
        barrier.wait(timeout=30)
        doc = _iv(alice)
        return repo.create_interview_reserved(alice, uuid.uuid4().hex, doc, d, 2)

    with ThreadPoolExecutor(2) as ex:
        outs = list(ex.map(go, range(2)))
    assert sorted(outs) == ["ok", "open_exists"]
    assert len(repo.list_open_interviews(alice)) == 1
    assert repo.get_usage_doc(alice, day).interviews == 1
    # a capped user: nothing written
    bob = f"bob-{uuid.uuid4().hex[:8]}"
    assert repo.create_interview_reserved(bob, uuid.uuid4().hex, _iv(bob),
                                          LimitDefaults(10, 0), 2) == "day_cap"  # fmt: skip
    assert repo.list_open_interviews(bob) == []


def test_interview_refund_cap_counts_on_the_reservation_day(repo):
    alice = f"alice-{uuid.uuid4().hex[:8]}"
    now = datetime(2026, 11, 21, 12, 0, tzinfo=UTC)
    got = []
    for _ in range(4):
        iid = uuid.uuid4().hex
        repo.create_interview(alice, iid, _iv(alice))
        done = repo.transition_interview(
            alice, iid, ("created", "live"), "abandoned", None, (now, 30.0, 3)
        )
        got.append(done.refunded)
    assert got == [True, True, True, False]
    assert repo.get_usage_doc(alice, "2026-11-21").interview_refunds == 3
