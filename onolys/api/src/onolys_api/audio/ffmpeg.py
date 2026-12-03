"""Run ffprobe and ffmpeg in a fresh interpreter with resource bounds."""

import json
import os
import resource
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from onolys_api.utils.constants import (
    AUDIO_ADDRESS_SPACE_BYTES,
    AUDIO_CPU_LIMIT_S,
    AUDIO_DEMUXERS,
    AUDIO_OPEN_FILES,
    AUDIO_OUTPUT_FILE_BYTES,
    FLAC_RATE_HZ,
    PROBE_TIMEOUT_S,
    TRANSCODE_TIMEOUT_S,
)


class ToolError(Exception):
    """ffprobe/ffmpeg failed, timed out or produced unreadable output (message has no content)."""


@dataclass(frozen=True)
class ProbeResult:
    """Stream counts and media metadata used to validate a recording."""
    duration_s: float | None  # None when the container carries no duration
    audio_streams: int = 1
    video_streams: int = 0  # attached cover art does not count
    codec_name: str | None = None  # first audio stream's codec (ffprobe `codec_name`)


class AudioTools(Protocol):
    """Media inspection and conversion interface shared by the worker and test doubles."""
    def probe(self, path: Path, fmt: str | None = None) -> ProbeResult:
        """Inspect a local recording for stream types, codec and play length."""
        ...
    def to_flac(
        self, src: Path, dst: Path, max_seconds: float | None = None, fmt: str | None = None
    ) -> None:
        """Write the first audio stream as mono FLAC, with an optional time limit."""
        ...


def _input_opts(fmt: str | None) -> list[str]:
    """Limit reads to local files and select a demuxer when the format is recognized."""
    opts = ["-protocol_whitelist", "file"]  # local files only: no http/tcp/concat redirects
    if fmt in AUDIO_DEMUXERS:
        opts += ["-f", AUDIO_DEMUXERS[fmt]]
    return opts


class FfmpegTools:
    """Real tools: `ffprobe` and `ffmpeg` from PATH (both are in the image)."""

    def probe(self, path: Path, fmt: str | None = None) -> ProbeResult:
        """Read stream metadata in a bounded subprocess, excluding cover art from video counts."""
        cmd = ["ffprobe", "-v", "error", *_input_opts(fmt)]
        cmd += ["-show_streams", "-show_format", "-of", "json", str(path)]
        try:
            out = subprocess.run(
                [sys.executable, "-m", "onolys_api.audio.ffmpeg", *cmd],
                capture_output=True,
                timeout=PROBE_TIMEOUT_S,
                check=True,
                stdin=subprocess.DEVNULL,
            ).stdout
            info = json.loads(out)
        except (subprocess.SubprocessError, OSError, ValueError):
            raise ToolError("ffprobe failed") from None
        audio = video = 0
        codec = None
        for s in info.get("streams", []):
            kind = s.get("codec_type")
            if kind == "audio":
                audio += 1
                if codec is None and isinstance(s.get("codec_name"), str):
                    codec = s["codec_name"]
            elif kind == "video" and not s.get("disposition", {}).get("attached_pic"):
                video += 1
        return ProbeResult(
            duration_s=_duration(info.get("format", {}).get("duration"), info.get("streams", [])),
            audio_streams=audio,
            video_streams=video,
            codec_name=codec,
        )

    def to_flac(
        self, src: Path, dst: Path, max_seconds: float | None = None, fmt: str | None = None
    ) -> None:
        """Convert to mono at the transcription sample rate and reject missing or empty output."""
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", *_input_opts(fmt)]
        cmd += ["-i", str(src), "-map", "0:a:0", "-vn"]
        if max_seconds is not None:
            cmd += ["-t", f"{max_seconds:.3f}"]
        cmd += ["-ac", "1", "-ar", str(FLAC_RATE_HZ), "-c:a", "flac", str(dst)]
        try:
            subprocess.run(
                [sys.executable, "-m", "onolys_api.audio.ffmpeg", *cmd],
                capture_output=True, timeout=TRANSCODE_TIMEOUT_S, check=True,
                stdin=subprocess.DEVNULL,
            )  # fmt: skip
        except (subprocess.SubprocessError, OSError):
            raise ToolError("ffmpeg failed") from None
        if not dst.is_file() or dst.stat().st_size == 0:
            raise ToolError("ffmpeg produced no output")


def _duration(fmt_duration, streams: list[dict]) -> float | None:
    """Use the first nonnegative length from the container or an audio stream."""
    for raw in (
        fmt_duration,
        *(s.get("duration") for s in streams if s.get("codec_type") == "audio"),
    ):
        try:
            value = float(raw)
        except (TypeError, ValueError):
            continue
        if value >= 0:
            return value
    return None


def _limit_child() -> None:
    """Runs in a fresh interpreter before exec: cap CPU, memory, output, handles."""
    for which, value in (
        (resource.RLIMIT_CPU, AUDIO_CPU_LIMIT_S),
        (resource.RLIMIT_AS, AUDIO_ADDRESS_SPACE_BYTES),
        (resource.RLIMIT_FSIZE, AUDIO_OUTPUT_FILE_BYTES),
        (resource.RLIMIT_NOFILE, AUDIO_OPEN_FILES),
    ):
        resource.setrlimit(which, (value, value))


if __name__ == "__main__":
    _limit_child()
    os.execvp(sys.argv[1], sys.argv[1:])
