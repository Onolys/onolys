"""Rating persistence and the first-run hook share the committed final revision."""

import pytest

from onolys_api.config import Settings
from onolys_api.data.models import SessionDoc, SessionStatusDoc
from onolys_api.rating import cards
from onolys_api.repo.base import NotFoundError


def test_final_is_committed_before_first_run_and_survives_hook_failure(
    repo_factory, blobs, monkeypatch,
):
    repo = repo_factory(blobs)
    uid, sid = "owner", "rating-card"
    repo.create_session(
        uid, sid, SessionDoc(id=sid, uid=uid), SessionStatusDoc(id=sid, uid=uid),
    )
    calls = []

    def start(repository, queue, owner, session_id, settings, request_id):
        session = repository.get_session(owner, session_id)
        final, draft = cards.read_rating(repository, owner, session_id)
        assert session.rating_submitted and not session.has_rating
        assert session.change_goal == "drink less"
        assert final.no_rating and not final.has_rating and draft is None
        assert repository.get_status(owner, session_id).rating_submitted
        calls.append((queue, settings, request_id, final.id))
        raise RuntimeError("hook failed after commit")

    monkeypatch.setattr(cards, "maybe_start_first_run", start)
    settings = Settings(env="test")
    with pytest.raises(RuntimeError, match="hook failed after commit"):
        cards.save_rating(
            repo, None, settings, uid, sid, {"change_goal": "drink less"},
            final=True, no_rating=False, request_id="request-card",
        )
    final, _ = cards.read_rating(repo, uid, sid)
    assert calls == [(None, settings, "request-card", final.id)]
    assert final.schema_version == "miti-1"
    with pytest.raises(NotFoundError):
        cards.read_rating(repo, "other", sid)
