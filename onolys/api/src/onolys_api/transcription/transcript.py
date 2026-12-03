"""Atomic storage for a session transcript upload."""

from collections.abc import Callable
from uuid import uuid4

from onolys_engine import Transcript

from onolys_api.data.models import SessionDoc, TranscriptDoc
from onolys_api.external.gcs import blobs as large
from onolys_api.utils import paths
from onolys_api.utils.constants import (
    SESSION_AWAITING_INPUT,
    SESSION_CREATED,
    TRANSCRIPT_ID,
    TRANSCRIPTS_COLLECTION,
)
from onolys_api.utils.transcript_input import session_language


def store_transcript(
    db, blobs, uid: str, sid: str, session: SessionDoc, transcript: Transcript,
    clinician: str | None, *, transition_plan: Callable, transition_session: Callable,
) -> None:  # fmt: skip
    """Synchronous storage/Firestore sequence; call from a worker thread when on the event loop."""
    # ONE transaction: the `created` check, the transcript doc and the move to
    # `awaiting_input` commit together, so two concurrent PUTs cannot both write.
    pointer = large.pack(
        blobs,
        paths.transcript_upload_key(uid, sid, uuid4().hex),
        transcript.model_dump(mode="json"),
    )  # a unique key: the losing PUT must not overwrite the winner's blob
    language = session_language(session.language, transcript.language)
    tdoc = TranscriptDoc.build(transcript, pointer, language)
    try:
        transition_session(db,
            uid, sid,
            transition_plan(
                to=SESSION_AWAITING_INPUT, step=None, only_from=(SESSION_CREATED,),
                flags={"transcript_ready": True, "speaker_confirmed": clinician is not None},
                extra_fields={
                    "clinician_speaker": clinician, "stt": None,
                    "language": language,
                },
            ),
            children=((
                paths.relative_child(TRANSCRIPTS_COLLECTION, TRANSCRIPT_ID), tdoc.to_store(), False,
            ),),
        )  # fmt: skip
    except Exception:
        if pointer is not None:
            blobs.delete(pointer.key)
        raise
