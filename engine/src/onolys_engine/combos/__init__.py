"""The allowed (segment, coder, add-on) combinations, and add-on file lookup.

`combos.yaml` in this folder lists every combination a pipeline may use. It is a check only: it
never supplies a value to a pipeline. An add-on is a text file in this folder, or `none`.
The loader reads the file once; hashing it for the run record is the caller's job."""

from dataclasses import dataclass
from pathlib import Path

import yaml

from onolys_engine.constants import COMBOS_DIR, COMBOS_FILE, SEGMENT_KINDS
from onolys_engine.errors import ConfigError


@dataclass(frozen=True)
class Combo:
    segment: str
    coder: str
    addon: str


def load_combos(folder: Path = COMBOS_DIR) -> list[Combo]:
    """Read the table from `folder` (the shipped folder unless a test passes its own)."""
    rows = yaml.safe_load((folder / COMBOS_FILE).read_text(encoding="utf-8")) or []
    combos = []
    for row in rows:
        try:
            combo = Combo(row["segment"], row["coder"], row["addon"])
        except (KeyError, TypeError):
            raise ConfigError(f"{COMBOS_FILE}: bad row {row!r}") from None
        if combo.segment not in SEGMENT_KINDS:
            raise ConfigError(f"{COMBOS_FILE}: unknown segment {combo.segment!r}")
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
