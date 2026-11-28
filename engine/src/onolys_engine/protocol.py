"""Load a protocol: `protocol.yaml` (items, rules, summaries) plus one `definitions/<id>.md` per
item (its definition, then optional `## Examples` as a `- ` list)."""

from pathlib import Path

import yaml

from .constants import DEFINITIONS_DIR, PROTOCOL_FILE, PROTOCOLS_DIR
from .request import ProtocolInfo
from .scoring.provenance import hash_files

EXAMPLES_HEADING = "\n## Examples\n"


def load_protocol(name: str, root: Path = PROTOCOLS_DIR) -> ProtocolInfo:
    folder = root / name
    data = yaml.safe_load((folder / PROTOCOL_FILE).read_text(encoding="utf-8"))
    definitions = sorted((folder / DEFINITIONS_DIR).glob("*.md"))
    for item in data["items"]:
        text = (folder / DEFINITIONS_DIR / f"{item['id']}.md").read_text(encoding="utf-8")
        definition, _, examples = text.partition(EXAMPLES_HEADING)
        item["definition"] = definition.strip()
        item["examples"] = [ln[2:] for ln in examples.splitlines() if ln.startswith("- ")]
    return ProtocolInfo(
        id=data["id"],
        version=str(data["version"]),
        hash=hash_files([folder / PROTOCOL_FILE, *definitions]),
        data=data,
    )
