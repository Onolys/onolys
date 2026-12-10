"""Reading a session's stored transcript."""

from onolys_engine import Transcript

from onolys_api.external.firestore.store import Db
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.lifecycle import owned_open
from onolys_api.sessions.models import SessionDoc
from onolys_api.sessions.state import invalid_state
from onolys_api.utils.constants import TRANSCRIPT_ID


def _ready_session(db: Db, uid: str, sid: str) -> SessionDoc:
    """Require a session open for reading with its transcript already stored."""
    session = owned_open(db, uid, sid)
    if not session.transcript_ready:
        raise invalid_state()
    return session


def _transcript(db: Db, uid: str, sid: str) -> Transcript:
    """Load the full text and speaker turns from the session's canonical document."""
    tdoc = sessions_docs.get_transcript(db, uid, sid, TRANSCRIPT_ID)
    assert tdoc.transcript is not None
    return tdoc.transcript


def read_transcript(db: Db, uid: str, sid: str) -> tuple[Transcript, str | None]:
    """Project roles from the stored clinician speaker, leaving the stored transcript as is."""
    session = _ready_session(db, uid, sid)
    transcript = _transcript(db, uid, sid)
    who = session.clinician_speaker
    return transcript.model_copy(update={
        "turns": [
            turn.model_copy(update={
                "role": (
                    None if who is None or turn.speaker == "unknown"
                    else "clinician" if turn.speaker == who else "client"
                ),
            })
            for turn in transcript.turns
        ],
    }), who
