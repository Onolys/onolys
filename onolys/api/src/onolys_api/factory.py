"""Build database and provider dependencies from settings."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from onolys_api.external.firestore.store import Db
from onolys_api.external.gcs.blobs import BlobStore, build_blobs
from onolys_api.external.stt.providers import FixtureStt
from onolys_api.external.stt.types import SttAdapter
from onolys_api.external.voice.provider import FixtureVoice, VoiceAdapter, build_voice_adapter
from onolys_api.pipeline.engine import Evaluation
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import LOCAL_ENVS


@dataclass(frozen=True)
class Adapters:
    """Provider clients that task handlers share for transcription, evaluation and voice."""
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
    from onolys_api.external.stt.providers import RealStt
    from onolys_api.pipeline.engine import RealEvaluation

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


def blobs_from_settings(settings: Settings) -> BlobStore:
    """The product's blob store: a local folder in local/test without a bucket, else GCS."""
    return build_blobs(
        bucket=settings.session_bucket, project=settings.gcp_project,
        signer_email=settings.blob_signer_email, local=settings.env in LOCAL_ENVS,
        local_root=settings.fake_blob_dir, local_base_url=settings.fake_blob_base_url,
    )


def build_db(settings: Settings, blobs: BlobStore | None = None) -> Db:
    """Build the shared database handle using explicit settings and clients."""
    from onolys_api.external.firestore.store import make_firestore_client

    if blobs is None:
        blobs = blobs_from_settings(settings)
    return Db(make_firestore_client(settings), blobs)
