"""Engine adapters: the only seam to the engines. `ADAPTERS=stub|real`."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from onolys_api.adapters.base import (
    AdapterError,
    AuthLinks,
    EmailSender,
    Evaluation,
    EvaluationOutput,
    ProgressCb,
    Stage,
    StageStatus,
    Stt,
    Voice,
)
from onolys_api.adapters.fake import (
    FakeAuthLinks,
    FakeEmailSender,
)
from onolys_api.config import Settings
from onolys_api.transcription.fixture import FixtureStt
from onolys_api.voice.fixture import FixtureVoice

__all__ = [
    "AuthLinks", "FakeAuthLinks", "build_auth_links",
    "EmailSender", "FakeEmailSender", "build_email_sender",
    "AdapterError", "Adapters", "Evaluation", "EvaluationOutput",
    "FixtureStt", "ProgressCb", "Stage", "StageStatus", "Stt", "Voice",
    "build_adapters",
    "build_voice_adapter",
]  # fmt: skip


@dataclass(frozen=True)
class Adapters:
    stt: Stt
    evaluation: Evaluation
    voice: Voice = field(default_factory=FixtureVoice)


def build_adapters(
    settings: Settings,
    *,
    stt_registry: Mapping[str, Callable[[], Any]] | None = None,
    llm_factory: Callable[[str | None], Any] | None = None,
) -> Adapters:
    """Select provider clients; stub mode runs the same engine with fixture inference."""
    from onolys_api.adapters.real import RealEvaluation, RealStt, RealVoice

    if settings.adapters == "stub":
        return Adapters(stt=FixtureStt(), evaluation=RealEvaluation(settings), voice=FixtureVoice())
    evaluation = RealEvaluation(settings, llm_factory=llm_factory)
    return Adapters(stt=RealStt(stt_registry), evaluation=evaluation, voice=RealVoice())


def build_voice_adapter(settings: Settings) -> Voice:
    """The voice service needs only `Voice` (no STT or evaluation wiring)."""
    if settings.adapters == "stub":
        return FixtureVoice()
    from onolys_api.adapters.real import RealVoice

    return RealVoice()


def build_email_sender(settings: Settings) -> EmailSender:
    if settings.adapters == "stub":
        return FakeEmailSender()
    from onolys_api.adapters.real import ResendEmailSender, UnconfiguredEmailSender

    if not settings.resend_api_key:
        return UnconfiguredEmailSender()
    return ResendEmailSender(settings.resend_api_key, settings.email_from)


def build_auth_links(settings: Settings) -> AuthLinks:
    if settings.adapters == "stub":
        return FakeAuthLinks()
    from onolys_api.adapters.real import FirebaseAuthLinks

    return FirebaseAuthLinks(settings.auth_project or settings.gcp_project, settings.app_base_url)
