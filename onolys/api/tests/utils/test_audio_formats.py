"""Supported audio formats and their media types."""

from onolys_api.utils.audio_formats import media_types, sniff


def test_audio_formats():
    assert sniff(b"RIFF\0\0\0\0WAVE") == "wav"
    assert sniff(b"junk") is None
    assert "audio/mpeg" in media_types("mp3")
    assert media_types("wave") == frozenset()
