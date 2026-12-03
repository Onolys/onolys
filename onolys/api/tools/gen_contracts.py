"""Generate OpenAPI and public request/response schemas without cloud credentials or RPCs.

The public error schema is hand-written and checked against the model by tests.
"""

import argparse
import json
import sys
from pathlib import Path

from google.auth.credentials import AnonymousCredentials
from google.cloud.firestore import Client
from pydantic import BaseModel

from onolys_api.app import create_app
from onolys_api.external.firestore.store import Db
from onolys_api.external.gcs.local import LocalBlobStore
from onolys_api.rating.validate import rating_schema
from onolys_api.routes.audio import AudioUploadRequest, AudioUploadResponse, UploadLimits
from onolys_api.routes.rating import RatingRequest, RatingSaved, RatingView
from onolys_api.routes.runs import (
    ReportList,
    ReportView,
    RunList,
    RunRequest,
    RunStarted,
    RunView,
)
from onolys_api.routes.sessions import CreateSessionRequest, SessionDetail, SessionList
from onolys_api.routes.transcript import (
    ConfirmRequest,
    ConfirmResponse,
    SpeakersView,
    TranscriptView,
)
from onolys_api.sessions.creation import CreateSessionResponse
from onolys_api.utils.config import Settings

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OUT = ROOT / "onolys/api/openapi.json"
OUT_DIR = ROOT / "docs/contracts/public"
MODELS: dict[str, type[BaseModel]] = {
    "sessions/create-session-request": CreateSessionRequest,
    "sessions/create-session-response": CreateSessionResponse,
    "sessions/session-detail": SessionDetail,
    "sessions/session-list": SessionList,
    "audio/audio-upload-request": AudioUploadRequest,
    "audio/audio-upload-response": AudioUploadResponse,
    "audio/upload-limits": UploadLimits,
    "rating/rating-request": RatingRequest,
    "rating/rating-saved": RatingSaved,
    "rating/rating-view": RatingView,
    "transcript/speakers-view": SpeakersView,
    "transcript/confirm-request": ConfirmRequest,
    "transcript/confirm-response": ConfirmResponse,
    "transcript/transcript-view": TranscriptView,
    "runs/run-request": RunRequest,
    "runs/run-started": RunStarted,
    "runs/run-view": RunView,
    "runs/run-list": RunList,
    "runs/report-view": ReportView,
    "runs/report-list": ReportList,
}


def render_all() -> dict[str, str]:
    out: dict[str, str] = {}
    for key, model in MODELS.items():
        stem = Path(key).name
        schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "$id": f"{stem}.schema.json",
            **model.model_json_schema(mode="serialization"),
        }
        out[f"{key}.schema.json"] = (
            json.dumps(schema, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
        )
    # The rating card schema comes from the engine protocol.
    out["rating/rating-card.schema.json"] = (
        json.dumps(rating_schema(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    )
    return out


def render() -> str:
    # fixed settings: output must not depend on the caller's environment
    blobs = LocalBlobStore()
    # Schema inspection performs no repository RPC or blob operations.
    client = Client(project="demo-onolys", credentials=AnonymousCredentials())
    try:
        app = create_app(
            Settings(env="test", service_mode="combined", auth_project="demo-onolys"),
            db=Db(client, blobs),
            blobs=blobs,
        )
        return json.dumps(app.openapi(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    finally:
        client.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail on stale files; write nothing")
    parser.add_argument(
        "--out", help="OpenAPI-only destination, or - for stdout (default: generate both)",
    )
    parser.add_argument("--contracts-dir", type=Path, help="public schema output directory")
    args = parser.parse_args(argv)
    if args.check and args.out == "-":
        parser.error("--check requires an OpenAPI file path, not stdout")
    outputs = {Path(args.out) if args.out else DEFAULT_OUT: render()}
    if args.out is None or args.contracts_dir is not None:
        directory = args.contracts_dir or OUT_DIR
        outputs.update({directory / name: text for name, text in render_all().items()})
    stale = []
    for path, text in outputs.items():
        if args.out == "-" and path == Path("-"):
            sys.stdout.write(text)
        elif args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                stale.append(str(path))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
    if stale:
        sys.stderr.write(f"stale contract files: {', '.join(stale)}\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
