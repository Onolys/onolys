"""Transcript input and the clinician selection gate for recorded sessions."""

from onolys_engine import Transcript

from onolys_api.config import Settings
from onolys_api.constants import (
    SAMPLE_MAX_CHARS,
    SAMPLES_PER_SPEAKER,
    SPEAKER_CONFIRM_STATES,
    TRANSCRIPT_ID,
)
from onolys_api.data.models import SessionDoc, SessionState
from onolys_api.errors import ApiError
from onolys_api.pipeline.engine import validate_coded_input
from onolys_api.pipeline.start import maybe_start_first_run
from onolys_api.repo.base import Repo
from onolys_api.sessions.lifecycle import owned_open
from onolys_api.sessions.state import invalid_state, transition_plan
from onolys_api.storage.base import BlobStore
from onolys_api.tasks.queue import TaskQueue
from onolys_api.transcription.transcript import store_transcript


def transcript_upload_session(repo: Repo, uid: str, sid: str) -> SessionDoc:
    """Typed transcripts belong only to newly created, non-interview sessions."""
    session = owned_open(repo, uid, sid)
    if session.state != "created" or session.interview_id:
        raise invalid_state()
    return session


def persist_transcript(
    repo: Repo, blobs: BlobStore, queue: TaskQueue | None, settings: Settings,
    uid: str, sid: str, session: SessionDoc, transcript: Transcript, clinician: str | None,
    request_id: str | None = None,
) -> SessionState:
    """Validate the coded selection, store once, and reconsider the first-run gate."""
    validate_coded_input(transcript, session.coded_span)
    store_transcript(
        repo, blobs, uid, sid, session, transcript, clinician, transition_plan=transition_plan
    )
    maybe_start_first_run(repo, queue, uid, sid, settings, request_id)
    return repo.get_session(uid, sid).state


def _ready_session(repo: Repo, uid: str, sid: str) -> SessionDoc:
    session = owned_open(repo, uid, sid)
    if not session.transcript_ready:
        raise invalid_state()
    return session


def _transcript(repo: Repo, uid: str, sid: str) -> Transcript:
    tdoc = repo.get_transcript(uid, sid, TRANSCRIPT_ID)
    assert tdoc.transcript is not None
    return tdoc.transcript


def _speakers(transcript: Transcript) -> list[dict]:
    out: dict[str, dict] = {}
    for turn in transcript.turns:
        if turn.speaker == "unknown":
            continue
        info = out.setdefault(turn.speaker, dict(speaker=turn.speaker, turn_count=0, samples=[]))
        info["turn_count"] += 1
        if len(info["samples"]) < SAMPLES_PER_SPEAKER:
            info["samples"].append(turn.text[:SAMPLE_MAX_CHARS])
    return list(out.values())


def get_speakers(repo: Repo, uid: str, sid: str) -> tuple[list[dict], str | None]:
    session = _ready_session(repo, uid, sid)
    return _speakers(_transcript(repo, uid, sid)), session.clinician_speaker


def confirm_speakers(
    repo: Repo, queue: TaskQueue | None, settings: Settings, uid: str, sid: str,
    clinician: str, request_id: str | None = None,
) -> SessionState:
    """Accept one clinician selection, including identical retries after work starts."""
    session = _ready_session(repo, uid, sid)
    if session.state in ("failed", "cancelled"):
        raise invalid_state()
    if session.speaker_confirmed:
        if session.clinician_speaker != clinician:
            raise invalid_state()
    else:
        if session.state not in SPEAKER_CONFIRM_STATES:
            raise invalid_state()
        if clinician not in {i["speaker"] for i in _speakers(_transcript(repo, uid, sid))}:
            raise ApiError.of(422, "invalid_parameters", "clinician_speaker: unknown speaker")
    outcome = repo.confirm_speaker(uid, sid, clinician, SPEAKER_CONFIRM_STATES)
    if outcome == "conflict":
        raise invalid_state()
    maybe_start_first_run(repo, queue, uid, sid, settings, request_id)
    return repo.get_session(uid, sid).state


def read_transcript(repo: Repo, uid: str, sid: str) -> tuple[Transcript, str | None]:
    """Project roles from the confirmed selection without changing the stored transcript."""
    session = _ready_session(repo, uid, sid)
    transcript = _transcript(repo, uid, sid)
    who = session.clinician_speaker if session.speaker_confirmed else None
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
