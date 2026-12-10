"""Create sessions over HTTP and seed a transcribed one, for route tests."""

from helpers.auth import emulator_token
from helpers.document_builders import store_transcript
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


async def create(client, **body):
    r = await client.post("/v1/sessions", headers=auth_headers(), json=body)
    assert r.status_code == 202, r.text
    return r.json()["session"]["id"]


def document():
    return {
        "turns": [
            {
                "id": "t1",
                "speaker": "Therapist",
                "text": WORDS,
            },
            {
                "id": "t2",
                "speaker": "Client",
                "text": WORDS,
            },
        ]
    }


def seed_transcribed(app, sid, doc):
    """Put the session where the transcribe task leaves it: the transcript is ready for detection."""
    from onolys_engine import Transcript

    store_transcript(
        app.state.db, UID, sid, TRANSCRIPT_ID, Transcript.model_validate(doc)
    )
    fields = {"state": "detecting", "step": "detect-clinician", "transcript_ready": True}
    sessions_docs.update_session(
        app.state.db, UID, sid, fields, status=fields
    )
