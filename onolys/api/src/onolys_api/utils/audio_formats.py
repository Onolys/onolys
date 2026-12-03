"""Audio format detection and accepted media types, shared by the product API and eval.

A leaf module (constants only) so eval can import it without the product audio pipeline.
"""

from onolys_api.utils.constants import ACCEPTED_FORMATS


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


def media_types(fmt: str) -> frozenset[str]:
    """Accepted MIME types for a format key (empty when the key is unknown)."""
    return frozenset(ACCEPTED_FORMATS.get(fmt, ((), ()))[0])
