"""The allowed (segment, coder, add-on) combinations, and add-on file lookup.

`combos.yaml` in this folder lists every combination a pipeline may use. It is a check only: it
never supplies a value to a pipeline. An add-on is a text file in this folder, or `none`.
The loader reads the file once; hashing it for the run record is the caller's job."""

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
    addon: str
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
            combo = Combo(row["segment"], row["coder"], row["addon"], row["model_kind"])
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


def addon_path(name: str, folder: Path = COMBOS_DIR) -> Path:
    """The add-on file for `name`; a missing file is a config error."""
    path = folder / name
    if (
        Path(name).name != name
        or "\\" in name
        or path.resolve().parent != folder.resolve()
    ):
        raise ConfigError(f"add-on name {name!r} must be a file name in the combos folder")
    if not path.is_file():
        raise ConfigError(f"add-on file {name!r} not found in {folder}")
    return path
