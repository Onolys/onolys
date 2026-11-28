"""Preset allowlist + STT resolution for `POST /sessions`.

Users pick only a preset *name*. Its `stt` is a key into stt_providers.yaml, resolved once
through the engine's `select_stt`; the result is stored on the session. Provider and model names are
never written here.
"""

import logging
import os
from collections.abc import Mapping
from pathlib import Path

from onolys_engine import ConfigError, PresetInfo, list_presets

from onolys_api.audio.rules import DEFAULT_MAX_DURATION_S
from onolys_api.config import Settings
from onolys_api.constants import LOCAL_ENVS
from onolys_api.data.models import SttInfo
from onolys_api.transcription.select import STT_FILE_NAME, load_stt_config, select_stt

log = logging.getLogger(__name__)
TEST_PRESET_PREFIX = "test-"  # forced-failure presets: every env except prod


class UnknownPreset(Exception):
    pass


class PresetResolver:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._catalog: dict[str, PresetInfo] | None = None
        self._stt_config: dict | None = None

    def _load(self) -> tuple[dict[str, PresetInfo], dict]:
        if self._catalog is None or self._stt_config is None:
            s = self._settings
            routes = Path(s.routes_file) if s.routes_file else None
            catalog = {p.name: p for p in list_presets(routes, s.default_preset or None)}
            stt_path = None
            if routes is not None and (routes.parent / STT_FILE_NAME).is_file():
                stt_path = routes.parent / STT_FILE_NAME
            self._stt_config = load_stt_config(stt_path)
            self._catalog = catalog
        return self._catalog, self._stt_config

    def public_names(self) -> set[str]:
        """Presets a user may name: default, ENABLED_EXTRA_PRESETS, `test-*` outside prod."""
        catalog, _ = self._load()
        s = self._settings
        names = {self._default_name(), *s.extra_presets}
        if s.env != "prod":
            names |= {n for n in catalog if n.startswith(TEST_PRESET_PREFIX)}
        return names

    def presets(self) -> list[PresetInfo]:
        """Public preset metadata; availability stays in this API layer."""
        catalog, _ = self._load()
        allowed = self.public_names()
        return [p for p in catalog.values() if p.name in allowed]

    def _default_name(self) -> str:
        catalog, _ = self._load()
        return next(p.name for p in catalog.values() if p.prod)

    def check_keys(self, environ: Mapping[str, str] | None = None) -> None:
        """Every enabled preset must exist and have its `api_key_env` set: fail fast in
        staging/prod, warn locally."""
        env = os.environ if environ is None else environ
        catalog, _ = self._load()
        missing: dict[str, list[str]] = {}
        for name in sorted(self.public_names()):
            if name not in catalog:
                raise ConfigError(f"enabled preset {name!r} is not in the routes file")
            for var in catalog[name].api_key_envs:
                if not env.get(var):
                    missing.setdefault(var, []).append(name)
        for var, presets in sorted(missing.items()):
            msg = f"{var} not set (needed by presets: {', '.join(sorted(set(presets)))})"
            if self._settings.env in LOCAL_ENVS:
                log.warning(msg)
            else:
                raise ConfigError(msg)

    def resolve(self, preset: str | None, language: str) -> tuple[str, SttInfo]:
        """(preset name, stt info). Unknown preset -> UnknownPreset."""
        catalog, stt_config = self._load()
        name = preset or self._default_name()
        if name not in self.public_names():
            raise UnknownPreset("not available")
        if name not in catalog:
            raise UnknownPreset("unknown preset")
        params = select_stt(catalog[name].extra.get("stt"), language, config=stt_config)
        return name, SttInfo(provider=params.provider, model=params.model, language=params.language)

    def max_audio_s(self, provider: str | None, model: str | None) -> float:
        """Longest audio the session STT takes (`max_audio_s` on its entry, else 20 min)."""
        _, stt_config = self._load()
        for entry in stt_config["providers"].values():
            if entry.get("provider") == provider and entry.get("model") == model:
                return float(entry.get("max_audio_s", DEFAULT_MAX_DURATION_S))
        return DEFAULT_MAX_DURATION_S
