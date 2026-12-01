"""One speaker projection for product and eval: filtering and truncation are the caller's options."""

from onolys_engine import Transcript

from onolys_api.audio_formats import media_types, sniff
from onolys_api.transcription.transcript import speaker_samples


def _transcript():
    rows = [("A", "aaaa"), ("unknown", "u"), ("B", "b"), ("A", "a2"), ("A", "a3"), ("A", "a4")]
    return Transcript.model_validate(
        {"turns": [{"id": f"t{i}", "speaker": s, "text": t} for i, (s, t) in enumerate(rows)]}
    )


def test_projection_options():
    t = _transcript()
    kept = speaker_samples(t, skip_unknown=True, max_chars=2)
    assert [s["speaker"] for s in kept] == ["A", "B"]
    assert kept[0] == {"speaker": "A", "turn_count": 4, "samples": ["aa", "a2", "a3"]}
    raw = speaker_samples(t, skip_unknown=False, max_chars=None)
    assert [s["speaker"] for s in raw] == ["A", "unknown", "B"]
    assert raw[0]["samples"] == ["aaaa", "a2", "a3"]


def test_audio_formats():
    assert sniff(b"RIFF\0\0\0\0WAVE") == "wav"
    assert sniff(b"junk") is None
    assert "audio/mpeg" in media_types("mp3")
    assert media_types("wave") == frozenset()
