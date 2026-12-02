"""Load manual metadata, definitions, rules and shared prompt resources for a protocol.

Definitions have an optional `## Examples` section as a `- ` list. Instructions and few-shot
sources retain their exact text, including trailing newlines, for rendering into prompts.
Global definitions render `{{levels}}` using the protocol's rating descriptions.
"""

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict

from ..scoring.provenance import hash_files
from ..utils.constants import (
    DEFINITIONS_DIR,
    FEWSHOT_DIR,
    INSTRUCTIONS_DIR,
    PROTOCOL_FILE,
    PROTOCOLS_DIR,
)
from .request import ProtocolInfo

EXAMPLES_HEADING = "\n## Examples\n"


class ProtocolFile(BaseModel):
    """Validate the fields stored in a protocol YAML file."""

    model_config = ConfigDict(extra="forbid", strict=True)

    pack_format: str | None = None
    id: str
    version: str | int | float
    source: dict[str, Any] | None = None
    speaker_roles: dict[str, str] | None = None
    groups: dict[str, list[str]] | None = None
    levels: dict[str, dict[int, str]] | None = None
    items: list[dict[str, Any]]
    rules: list[dict[str, Any]] | None = None
    summaries: list[dict[str, Any]] | None = None


def load_protocol(name: str, root: Path = PROTOCOLS_DIR) -> ProtocolInfo:
    """Load `protocol.yaml`, its definitions, and prompt sources such as
    `fewshot/code.json` and `fewshot/globals.json`.
    """
    folder = root / name
    raw = yaml.safe_load((folder / PROTOCOL_FILE).read_text(encoding="utf-8"))
    protocol = ProtocolFile.model_validate(raw)
    validated = protocol.model_dump(exclude_unset=True)
    # Keep the YAML key order in the data exposed to callers.
    data = {key: validated[key] for key in raw}
    definitions = sorted((folder / DEFINITIONS_DIR).glob("*.md"))
    instructions = sorted((folder / INSTRUCTIONS_DIR).glob("*.md"))
    fewshot = sorted(
        p for p in (folder / FEWSHOT_DIR).glob("*")
        if p.is_file() and p.suffix in {".json", ".md"}
    )
    data["instructions"] = {p.stem: p.read_text(encoding="utf-8") for p in instructions}
    data["fewshot"] = {f"{FEWSHOT_DIR}/{p.name}": p.read_text(encoding="utf-8") for p in fewshot}
    levels = data.get("levels", {})
    for item in data["items"]:
        text = (folder / DEFINITIONS_DIR / f"{item['id']}.md").read_text(encoding="utf-8")
        definition, _, examples = text.partition(EXAMPLES_HEADING)
        if item["id"] in levels:
            descriptions = levels[item["id"]]
            anchors = "; ".join(f"{level} {descriptions[level]}" for level in sorted(descriptions))
            definition = definition.replace("{{levels}}", anchors)
        item["definition"] = definition.strip()
        item["examples"] = [ln[2:] for ln in examples.splitlines() if ln.startswith("- ")]
    return ProtocolInfo(
        id=protocol.id,
        version=str(protocol.version),
        hash=hash_files([folder / PROTOCOL_FILE, *definitions, *instructions, *fewshot]),
        data=data,
    )
