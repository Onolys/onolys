"""Rating persistence and the first-run hook share the committed final revision."""

import pytest

from onolys_api.external.cloud_tasks.queue import InProcessQueue
from onolys_api.external.firestore.store import NotFoundError
from onolys_api.rating import cards
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.models import SessionDoc, SessionStatusDoc
from onolys_api.tasks.handlers import task_name
from onolys_api.utils.config import Settings


def test_final_is_committed_before_first_run_and_survives_hook_failure(
    db_factory, blobs, monkeypatch,
):
    repo = db_factory(blobs)
    uid, sid = "owner", "rating-card"
    sessions_docs.create_session(repo,
        uid, sid, SessionDoc(id=sid, uid=uid), SessionStatusDoc(id=sid, uid=uid),
    )
    calls = []

    def start(repository, queue, owner, session_id, settings, request_id):
        session = sessions_docs.get_session(repository, owner, session_id)
        final, draft = cards.read_rating(repository, owner, session_id)
        assert session.rating_submitted and not session.has_rating
        assert session.change_goal == "drink less"
        assert final.no_rating and not final.has_rating and draft is None
        assert sessions_docs.get_status(repository, owner, session_id).rating_submitted
        calls.append((queue, settings, request_id, final.id))
        raise RuntimeError("hook failed after commit")

    monkeypatch.setattr(cards, "maybe_start_first_run", start)
    settings = Settings(env="test")
    queue = InProcessQueue(task_name_fn=task_name)
    with pytest.raises(RuntimeError, match="hook failed after commit"):
        cards.save_rating(
            repo, queue, settings, uid, sid, {"change_goal": "drink less"},
            final=True, no_rating=False, request_id="request-card",
        )
    final, _ = cards.read_rating(repo, uid, sid)
    assert calls == [(queue, settings, "request-card", final.id)]
    assert final.schema_version == "miti-1"
    with pytest.raises(NotFoundError):
        cards.read_rating(repo, "other", sid)
