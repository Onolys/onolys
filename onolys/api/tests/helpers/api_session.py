"""Create sessions over HTTP and seed a transcribed one, for route tests."""

import pytest

from helpers.auth import emulator_token
from onolys_api.sessions import docs as sessions_docs
from onolys_api.utils.constants import TRANSCRIPT_ID

UID = "upload-user"


def auth_headers():
    return {"Authorization": "Bearer " + emulator_token(UID)}


WORDS = " ".join(["word"] * 30)


class Queue:
    def __init__(self):
        self.calls = []

    def enqueue(self, payload, delay_s=0):
        self.calls.append(payload)


@pytest.fixture
def queue(app):
    app.state.queue = Queue()
    return app.state.queue


async def create(client, **body):
    r = await client.post("/v1/sessions", headers=auth_headers(), json=body)
    assert r.status_code == 202, r.text
    return r.json()["session"]["id"]


def document(roles=True):
    return {
        "turns": [
            {
                "id": "t1",
                "speaker": "Therapist",
                "text": WORDS,
                **({"role": "clinician"} if roles else {}),
            },
            {
                "id": "t2",
                "speaker": "Client",
                "text": WORDS,
                **({"role": "client"} if roles else {}),
            },
        ]
    }


def seed_transcribed(app, sid, doc):
    """Put the session where the transcribe task leaves it: transcript stored, clinician set."""
    from onolys_engine import Transcript

    sessions_docs.put_transcript(
        app.state.db, UID, sid, TRANSCRIPT_ID, Transcript.model_validate(doc)
    )
    fields = {"state": "awaiting_input", "transcript_ready": True}
    sessions_docs.update_session(
        app.state.db, UID, sid, {**fields, "clinician_speaker": "Therapist"}, status=fields
    )
