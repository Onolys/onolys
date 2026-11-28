"""Replay word fixtures; the default dialogue is a packaged synthetic MITI role-play."""

import hashlib

from onolys_engine import InputError

from onolys_api.transcription import AudioRef, SttParams, SttRun, Word
from onolys_api.transcription.base import BaseSttAdapter

ADAPTER_VERSION = "fixture-1"


def uri_hash(uri: str) -> str:
    return hashlib.sha256(uri.encode("utf-8")).hexdigest()


def _dialogue(hint: str) -> list[Word]:
    from onolys_api.adapters.fixtures import fixture_data

    if hint == "no_speech":
        return []
    words = []
    position = 0
    # Begin with the clinician, retaining the established S1 clinician label in previews.
    for turn in fixture_data()["transcript"]["turns"][1:]:
        for token in turn["text"].split():
            words.append(
                Word(
                    text=token,
                    start_ms=position,
                    end_ms=position + 400,
                    speaker="A" if hint == "one_speaker" else turn["speaker"],
                )
            )
            position += 400
        position += 2500  # keep separate synthetic turns even in one-speaker failure mode
    return words


class FixtureStt(BaseSttAdapter):
    def __init__(
        self, fixtures: dict[str, list[Word]] | None = None, *, polls_before_ready: int = 0
    ):
        """Replay URI-hashed word lists, or the packaged synthetic dialogue when omitted."""
        self._fixtures = fixtures
        self._polls_before_ready = polls_before_ready
        self._jobs: dict[str, tuple[list[Word], str, int, str]] = {}
        self.submits = 0
        self.started: list[tuple[AudioRef, SttParams]] = []

    async def _submit(self, audio: AudioRef, params: SttParams) -> str:
        h = uri_hash(audio.uri)
        if self._fixtures is not None and h not in self._fixtures:
            raise InputError("no STT fixture for audio uri")
        hint = params.options.get("stub_hint", "ok") if self._fixtures is None else "ok"
        words = self._fixtures[h] if self._fixtures is not None else _dialogue(hint)
        self.submits += 1
        self.started.append((audio, params))
        handle = f"fixture:{h}:{self.submits}"
        self._jobs[handle] = (words, params.language, 0, hint)
        return handle

    async def _fetch(self, handle: str) -> tuple[list[Word], SttRun] | None:
        if handle not in self._jobs:
            raise InputError("unknown STT handle")
        words, lang, polls, hint = self._jobs[handle]
        if polls < self._polls_before_ready:
            self._jobs[handle] = (words, lang, polls + 1, hint)
            return None
        if hint == "transcription_failed":
            from onolys_api.adapters.base import AdapterError

            raise AdapterError("transcription_failed")
        run = SttRun(
            provider="fixture",
            model="fixture",
            language_requested=lang,
            language_detected=(
                ("en" if lang == "auto" else lang) if self._fixtures is None else None
            ),
            adapter_version=ADAPTER_VERSION,
        )
        return [w.model_copy() for w in words], run
