"""Measure peak memory of the `validate` step on a synthetic recording.

    uv run --package onolys-api python api/tools/measure_validate_memory.py [--minutes 25] \
        [--workdir DIR]

Generates a stereo 44.1 kHz 16-bit WAV (sine) with ffmpeg in WORKDIR (default: a temp dir next
to this script, removed afterwards), stages it in a LocalBlobStore, runs the real handler with
real ffprobe/ffmpeg, and prints peak RSS: this process (the Python worker) and the largest child
(ffmpeg). Peak working set of the worker ~ max(parent) + max(child) at worst. Linux only.
"""

import argparse
import os
import resource
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from google.auth.credentials import AnonymousCredentials
from google.cloud import firestore

from onolys_api.audio.ffmpeg import FfmpegTools
from onolys_api.audio.validate import make_validate_handler
from onolys_api.external.cloud_tasks.queue import InProcessQueue, TaskPayload
from onolys_api.external.firestore.store import Db
from onolys_api.external.gcs.local import LocalBlobStore
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.models import SessionDoc, SessionStatusDoc, SttInfo, UploadInfo
from onolys_api.sessions.state import advance
from onolys_api.tasks.handlers import HANDLER_SPECS, task_name
from onolys_api.tasks.runner import TaskRunner
from onolys_api.utils.config import Settings
from onolys_api.utils.paths import staging_key


def mib(kb: int) -> float:
    return kb / 1024


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=25.0)
    ap.add_argument("--workdir", default=None)
    args = ap.parse_args()
    work = Path(args.workdir) if args.workdir else Path(tempfile.mkdtemp(dir=Path(__file__).parent))
    work.mkdir(parents=True, exist_ok=True)
    try:
        wav = work / "sample.wav"
        subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",
             f"sine=frequency=300:duration={args.minutes * 60}", "-ac", "2", "-ar", "44100",
             "-c:a", "pcm_s16le", str(wav)],
            check=True,
        )  # fmt: skip
        size = wav.stat().st_size
        blobs = LocalBlobStore(work / "blobs")
        if os.environ.get("FIRESTORE_EMULATOR_HOST") not in {"127.0.0.1:8080", "localhost:8080"}:
            raise RuntimeError("Needs emulator: FIRESTORE_EMULATOR_HOST=127.0.0.1:8080")
        repo = Db(firestore.Client(project=f"demo-memory-{uuid.uuid4().hex[:16]}",
                                             credentials=AnonymousCredentials()), blobs)
        uid, sid, up = "u", "s", "up1"
        stt = SttInfo(provider="p", model="m")
        sessions_docs.create_session(
            repo, uid, sid, SessionDoc(uid=uid, state="validating", stt=stt),
            SessionStatusDoc(uid=uid, state="validating"),
        )
        upload = UploadInfo(upload_id=up, format="wav", content_type="audio/wav", size_bytes=size)
        sessions_docs.update_session(repo, uid, sid, {"upload": upload.model_dump()})
        blobs.upload_from(staging_key(uid, sid, up), wav, "audio/wav")

        runner = TaskRunner(
            repo,
            InProcessQueue(task_name_fn=task_name),
            handlers={
                "validate": HANDLER_SPECS["validate"].bind(
                    make_validate_handler(
                        blobs, FfmpegTools(), lambda provider, model: 1200.0, Settings(env="local"),
                    ),
                )
            },
            advance=advance,
        )
        t0 = time.monotonic()
        res = runner.handle(TaskPayload(kind="validate", uid=uid, sid=sid))
        dt = time.monotonic() - t0
        flac = blobs.root / uid / sid / "audio" / "canonical.flac"
        state = sessions_docs.get_session(repo, uid, sid).state
        print(f"outcome={res.outcome} state={state} seconds={dt:.1f}")
        print(
            f"input_wav_mib={size / 2**20:.1f} canonical_flac_mib={flac.stat().st_size / 2**20:.1f}"
        )
        print(f"peak_rss_python_mib={mib(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss):.1f}")
        print(f"peak_rss_largest_child_mib="
              f"{mib(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss):.1f}")  # fmt: skip
    finally:
        if not args.workdir:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
