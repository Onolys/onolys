"""Load config.toml (per-env GCP project, billing dataset, provider ids, secret ids)."""

from __future__ import annotations

import tomllib
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parent / "config.toml"


def load_config(path: Path = DEFAULT_PATH) -> dict[str, dict]:
    """Return {env_name: settings} from config.toml."""
    with open(path, "rb") as fh:
        return tomllib.load(fh)["envs"]
