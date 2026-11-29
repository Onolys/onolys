"""Build database and provider dependencies from settings."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from onolys_api.config import Settings
from onolys_api.data.blobs import BlobStore, build_blobs
from onolys_api.pipeline.engine import Evaluation
from onolys_api.repo.base import Repo
from onolys_api.transcription import SttAdapter
from onolys_api.transcription.providers import FixtureStt
from onolys_api.voice import VoiceAdapter
from onolys_api.voice.providers import FixtureVoice, build_voice_adapter


@dataclass(frozen=True)
class Adapters:
    stt: SttAdapter
    evaluation: Evaluation
    voice: VoiceAdapter = field(default_factory=FixtureVoice)


def build_adapters(
    settings: Settings,
    *,
    stt_registry: Mapping[str, Callable[[], Any]] | None = None,
    llm_factory: Callable[[str | None], Any] | None = None,
) -> Adapters:
    """Select provider clients; stub mode runs the same engine with fixture inference."""
    from onolys_api.pipeline.engine import RealEvaluation
    from onolys_api.transcription.providers import RealStt

    if settings.adapters == "stub":
        return Adapters(
            stt=FixtureStt(),
            evaluation=RealEvaluation(settings),
            voice=build_voice_adapter(settings),
        )
    evaluation = RealEvaluation(settings, llm_factory=llm_factory)
    return Adapters(
        stt=RealStt(stt_registry), evaluation=evaluation, voice=build_voice_adapter(settings)
    )


def build_db(settings: Settings, blobs: BlobStore | None = None):
    """Build the shared database handle using explicit settings and clients."""
    from onolys_api.data.store import Db
    from onolys_api.repo.firestore import make_firestore_client

    return Db(
        make_firestore_client(settings), blobs if blobs is not None else build_blobs(settings)
    )


def build_repo(settings: Settings, blobs: BlobStore) -> Repo:
    """Build the one repository implementation, using the emulator when configured."""
    from onolys_api.repo.firestore import FirestoreRepo

    return FirestoreRepo(build_db(settings, blobs))
