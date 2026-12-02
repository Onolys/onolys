"""The allowed (segment, coder) combinations.

`config/contracts/combos.yaml` lists every combination a pipeline may use. It is a check only: it
never supplies a value to a pipeline."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml

from onolys_engine.constants import COMBOS_DIR, COMBOS_FILE, MODEL_KINDS, SEGMENT_KINDS
from onolys_engine.errors import ConfigError, InputError


@dataclass(frozen=True)
class Combo:
    segment: str
    coder: str
    model_kind: Literal[*MODEL_KINDS]

    def check_kind(self, kind: str | None) -> None:
        """Raise if the model kind does not match this combination's required kind."""
        if kind != self.model_kind:
            raise InputError(f"expected model kind {self.model_kind!r}, got {kind!r}")


def load_combos(folder: Path = COMBOS_DIR) -> list[Combo]:
    """Read the table from `folder` (the shipped folder unless a test passes its own)."""
    rows = yaml.safe_load((folder / COMBOS_FILE).read_text(encoding="utf-8")) or []
    combos = []
    for row in rows:
        try:
            combo = Combo(row["segment"], row["coder"], row["model_kind"])
        except KeyError as exc:
            raise ConfigError(f"{COMBOS_FILE}: missing {exc.args[0]!r} in row {row!r}") from None
        except TypeError:
            raise ConfigError(f"{COMBOS_FILE}: bad row {row!r}") from None
        if combo.segment not in SEGMENT_KINDS:
            raise ConfigError(f"{COMBOS_FILE}: unknown segment {combo.segment!r}")
        if combo.model_kind not in MODEL_KINDS:
            raise ConfigError(f"{COMBOS_FILE}: model_kind must be one of {MODEL_KINDS}")
        combos.append(combo)
    return combos
