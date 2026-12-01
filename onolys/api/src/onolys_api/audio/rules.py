"""Accepted upload formats, byte signatures and published pre-check limits."""

from typing import TYPE_CHECKING, Any

from onolys_api.config import Settings
from onolys_api.constants import (
    ACCEPTED_FORMATS as ACCEPTED_FORMATS,
)
from onolys_api.constants import (
    CANONICAL_TYPES as CANONICAL_TYPES,
)
from onolys_api.constants import (
    MAX_UPLOAD_BYTES as MAX_UPLOAD_BYTES,
)
from onolys_api.constants import (
    MIN_DURATION_S as MIN_DURATION_S,
)
from onolys_api.constants import (
    SHORT_RECORDING_S as SHORT_RECORDING_S,
)
from onolys_api.constants import (
    UNKNOWN_DURATION_MARGIN_S as UNKNOWN_DURATION_MARGIN_S,
)

if TYPE_CHECKING:
    from onolys_api.pipeline.presets import PresetResolver

_MIME_ALIASES: dict[str, str] = {m: f for f, (ms, _) in ACCEPTED_FORMATS.items() for m in ms}
_EXT_ALIASES: dict[str, str] = {e: f for f, (_, es) in ACCEPTED_FORMATS.items() for e in es}
ACCEPTED_MIME_TYPES: tuple[str, ...] = tuple(_MIME_ALIASES)
ACCEPTED_EXTENSIONS: tuple[str, ...] = tuple(_EXT_ALIASES)


def resolve_format(content_type: str | None, filename_ext: str | None) -> str | None:
    """Map a browser content type (or, when it is empty, the file extension) to a format key.
    An unknown non-empty type is unsupported; it is never rescued by the extension."""
    ct = (content_type or "").split(";", 1)[0].strip().lower()
    if ct:
        return _MIME_ALIASES.get(ct)
    return _EXT_ALIASES.get((filename_ext or "").strip().lstrip(".").lower())


def upload_limits(settings: Settings, presets: "PresetResolver") -> dict[str, Any]:
    """Publish the validator limits; the duration is the default STT provider's `max_audio_s`."""
    stt = presets.resolve(None, "en")[1]  # the default STT preset
    max_duration_s = presets.max_audio_s(stt.provider, stt.model)
    return dict(
        max_bytes=MAX_UPLOAD_BYTES,
        max_duration_s=max_duration_s,
        interview_max_duration_s=settings.ai_max_seconds + settings.ai_tolerance_seconds,
        short_warning_s=SHORT_RECORDING_S,
        extensions=list(ACCEPTED_EXTENSIONS),
        mime_types=list(ACCEPTED_MIME_TYPES),
    )
