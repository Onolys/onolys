"""Allowed segment and coder combinations and their required model kinds."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml

from ..utils.constants import (
    ALLOWED_PIPELINES_DIR,
    ALLOWED_PIPELINES_FILE,
    MODEL_KINDS,
    SEGMENT_KINDS,
)
from ..utils.errors import ConfigError, InputError


@dataclass(frozen=True)
class AllowedPipeline:
    """A supported pairing of a transcript segmentation mode and a coder."""
    segment: str
    coder: str
    model_kind: Literal[*MODEL_KINDS]

    def check_kind(self, kind: str | None) -> None:
        """Raise if the model kind does not match the allowed pipeline's required kind."""
        if kind != self.model_kind:
            raise InputError(f"expected model kind {self.model_kind!r}, got {kind!r}")


def load_allowed_pipelines(folder: Path = ALLOWED_PIPELINES_DIR) -> list[AllowedPipeline]:
    """Load `allowed_pipelines.yaml` from the engine's config contracts by default."""
    rows = yaml.safe_load((folder / ALLOWED_PIPELINES_FILE).read_text(encoding="utf-8")) or []
    allowed_pipelines = []
    for row in rows:
        try:
            allowed_pipeline = AllowedPipeline(row["segment"], row["coder"], row["model_kind"])
        except KeyError as exc:
            raise ConfigError(
                f"{ALLOWED_PIPELINES_FILE}: missing {exc.args[0]!r} in row {row!r}"
            ) from None
        except TypeError:
            raise ConfigError(f"{ALLOWED_PIPELINES_FILE}: bad row {row!r}") from None
        if allowed_pipeline.segment not in SEGMENT_KINDS:
            raise ConfigError(
                f"{ALLOWED_PIPELINES_FILE}: unknown segment {allowed_pipeline.segment!r}"
            )
        if allowed_pipeline.model_kind not in MODEL_KINDS:
            raise ConfigError(f"{ALLOWED_PIPELINES_FILE}: model_kind must be one of {MODEL_KINDS}")
        allowed_pipelines.append(allowed_pipeline)
    return allowed_pipelines
