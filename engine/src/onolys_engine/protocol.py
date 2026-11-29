"""Load manual metadata, definitions, rules and shared prompt resources for a protocol.

Definitions have an optional `## Examples` section as a `- ` list. Instructions and few-shot
sources retain their exact text, including trailing newlines, for rendering into prompts.
"""

from pathlib import Path

import yaml

from .constants import DEFINITIONS_DIR, FEWSHOT_DIR, INSTRUCTIONS_DIR, PROTOCOL_FILE, PROTOCOLS_DIR
from .request import ProtocolInfo
from .scoring.provenance import hash_files

EXAMPLES_HEADING = "\n## Examples\n"


def load_protocol(name: str, root: Path = PROTOCOLS_DIR) -> ProtocolInfo:
    folder = root / name
    data = yaml.safe_load((folder / PROTOCOL_FILE).read_text(encoding="utf-8"))
    definitions = sorted((folder / DEFINITIONS_DIR).glob("*.md"))
    instructions = sorted((folder / INSTRUCTIONS_DIR).glob("*.md"))
    fewshot = sorted(
        p for p in (folder / FEWSHOT_DIR).glob("*")
        if p.is_file() and p.suffix in {".json", ".md"}
    )
    data["instructions"] = {p.stem: p.read_text(encoding="utf-8") for p in instructions}
    data["fewshot"] = {f"{FEWSHOT_DIR}/{p.name}": p.read_text(encoding="utf-8") for p in fewshot}
    for item in data["items"]:
        text = (folder / DEFINITIONS_DIR / f"{item['id']}.md").read_text(encoding="utf-8")
        definition, _, examples = text.partition(EXAMPLES_HEADING)
        item["definition"] = definition.strip()
        item["examples"] = [ln[2:] for ln in examples.splitlines() if ln.startswith("- ")]
    return ProtocolInfo(
        id=data["id"],
        version=str(data["version"]),
        hash=hash_files([folder / PROTOCOL_FILE, *definitions, *instructions, *fewshot]),
        data=data,
    )
