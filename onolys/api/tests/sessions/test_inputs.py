"""Recording-independent transcript input uses the same storage and speaker gate."""

import json

import pytest
from helpers.transcript_upload import document

from onolys_api.external.cloud_tasks.queue import InProcessQueue
from onolys_api.external.firestore.doc import utcnow
from onolys_api.external.firestore.store import NotFoundError
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.inputs import (
    confirm_speakers,
    persist_transcript,
    read_transcript,
    transcript_upload_session,
)
from onolys_api.sessions.models import SessionDoc, SessionStatusDoc
from onolys_api.tasks.handlers import task_name
from onolys_api.utils.transcript_input import decode_transcript


def test_unroled_upload_is_detected_and_roles_are_applied(db_factory, blobs, settings):
    repo = db_factory(blobs)
    queue = InProcessQueue(task_name_fn=task_name)
    now = utcnow()
    sessions_docs.create_session(repo,
        "owner", "session", SessionDoc(uid="owner", created_at=now, updated_at=now),
        SessionStatusDoc(uid="owner", updated_at=now),
    )
    session = transcript_upload_session(repo, "owner", "session")
    transcript, clinician = decode_transcript(json.dumps(document(False)).encode(), "application/json")
    assert clinician is None
    assert persist_transcript(
        repo, blobs, queue, settings, "owner", "session", session, transcript, clinician
    ) == "awaiting_input"
    read, selected = read_transcript(repo, "owner", "session")
    assert selected in ("Therapist", "Client")
    assert {turn.role for turn in read.turns} == {"clinician", "client"}
    with pytest.raises(NotFoundError):
        read_transcript(repo, "stranger", "session")
