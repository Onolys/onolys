"""Final rating goals are committed before a recording can start."""

import pytest

from onolys_api.external.firestore.store import NotFoundError
from onolys_api.rating import cards
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.models import SessionDoc, SessionStatusDoc


def test_final_goal_and_rating_flags_are_committed_together(db_factory, blobs):
    repo = db_factory(blobs)
    uid, sid = "owner", "rating-card"
    sessions_docs.create_session(
        repo, uid, sid, SessionDoc(id=sid, uid=uid), SessionStatusDoc(id=sid, uid=uid),
    )
    result = cards.save_rating(
        repo, uid, sid, {"change_goal": "drink less"}, final=True,
    )
    session = sessions_docs.get_session(repo, uid, sid)
    final, draft = cards.read_rating(repo, uid, sid)
    assert session.rating_submitted and not session.has_rating
    assert session.change_goal == "drink less"
    assert final.id == result["rating_id"] and final.schema_version == "miti-1"
    assert final.no_rating and not final.has_rating and draft is None
    assert sessions_docs.get_status(repo, uid, sid).rating_submitted
    with pytest.raises(NotFoundError):
        cards.read_rating(repo, "other", sid)
