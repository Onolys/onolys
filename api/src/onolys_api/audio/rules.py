"""Accepted upload formats, browser MIME aliases and byte signatures."""

from onolys_api.constants import (
    ACCEPTED_FORMATS as ACCEPTED_FORMATS,
)
from onolys_api.constants import (
    CANONICAL_TYPES as CANONICAL_TYPES,
)
from onolys_api.constants import (
    DEFAULT_MAX_DURATION_S as DEFAULT_MAX_DURATION_S,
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


def sniff(head: bytes) -> str | None:
    """Format key from the first bytes of the file, or None."""
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "wav"
    if head[:4] == b"OggS":
        return "ogg"
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return "webm"
    if head[4:8] == b"ftyp":
        return "m4a"
    if head[:3] == b"ID3" or (len(head) >= 2 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0):
        return "mp3"
    return None
