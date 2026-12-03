"""Prompt text: templates with `{{placeholders}}` rendered by Jinja2 from the protocol.

Templates are read as written, so a prompt file has no trailing newline when the rendered text
must not end with one (`keep_trailing_newline` keeps whatever the file has).
"""

import json
from pathlib import Path
from typing import Any

from jinja2 import Environment, StrictUndefined
from pydantic import BaseModel

from onolys_engine.implementation.core.state import RunCtx
from onolys_engine.implementation.scoring.provenance import hash_files
from onolys_engine.implementation.utils.errors import ConfigError

_ENV = Environment(undefined=StrictUndefined, keep_trailing_newline=True, autoescape=False)


def render(template: str, **variables: Any) -> str:
    """Fill `{{name}}` placeholders; an unknown placeholder raises (`StrictUndefined`)."""
    return _ENV.from_string(template).render(**variables)


def read(folder: Path, name: str) -> str:
    """Load UTF-8 text from a path relative to the evaluation folder."""
    return (folder / name).read_text(encoding="utf-8")


def read_prompt(ctx: RunCtx, name: str, *, tips: bool = False) -> str:
    """Read the framing actually used and record its source on this engine run."""
    text = read(ctx.folder, name)
    digest = hash_files([ctx.folder / name])
    ctx.prompt_hashes[name] = digest
    if tips:
        ctx.tip_prompt_hashes[name] = digest
    return text


def output_format(response_model: type[BaseModel]) -> str:
    """Describe the reply using the same model supplied to the client, in field order."""
    return json.dumps(response_model.model_json_schema(), ensure_ascii=False, indent=2)


def instruction_variables(protocol_data: dict[str, Any]) -> dict[str, str]:
    """The protocol's instruction files by name (`preamble`, `coding_rules`, `disclaimer`, ...);
    a prompt uses the ones it names, and a name it uses but the protocol lacks stays undefined."""
    return dict(protocol_data.get("instructions", {}))


def items_of(protocol_data: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    """Select protocol entries by kind without changing their declared order."""
    return [i for i in protocol_data["items"] if i["kind"] == kind]


def codes_block(protocol_data: dict[str, Any], ids: list[str] | None = None) -> str:
    """Count definitions from the protocol, all of them or only `ids`."""
    lines = ["## Codes"]
    for item in items_of(protocol_data, "count"):
        if ids is not None and item["id"] not in ids:
            continue
        lines.append(f"- {item['id']} ({item['label']}): {' '.join(item['definition'].split())}")
        for ex in item.get("examples", []):
            lines.append(f'    - example: "{ex}"')
    return "\n".join(lines)


def globals_block(protocol_data: dict[str, Any]) -> str:
    """Format rating definitions with their score ranges and defaults for the model."""
    lines = ["## Globals"]
    for item in items_of(protocol_data, "global"):
        s = item["scale"]
        lines.append(
            f"- {item['id']} ({item['label']}), scale {s['min']}-{s['max']}, default "
            f"{s['default']}: {' '.join(item['definition'].split())}"
        )
    return "\n".join(lines)


def items_block(protocol_data: dict[str, Any]) -> str:
    """List each protocol entry's ID, label and kind for the coaching prompt."""
    lines = ["## Items"] + [
        f"- {i['id']} ({i['label']}, {i['kind']})" for i in protocol_data["items"]
    ]
    return "\n".join(lines)


def fewshot_block(source: str, *, name: str) -> str:
    """Format input and output examples from JSON such as `code.json` or `globals.json`."""
    try:
        raw = json.loads(source)
    except json.JSONDecodeError as exc:
        location = f"line {exc.lineno}, column {exc.colno}"
        raise ConfigError(f"{name}: invalid JSON at {location}") from None
    if not isinstance(raw, list):
        raise ConfigError(f"{name}: expected a list of few-shot examples")
    blocks = []
    for n, ex in enumerate(raw, 1):
        if not isinstance(ex, dict) or not all(
            isinstance(ex.get(key), dict) for key in ("input", "output")
        ):
            raise ConfigError(f"{name} example {n}: expected input and output objects")
        inp, out = ex["input"], ex["output"]
        inp = json.dumps(inp, ensure_ascii=False, indent=2)
        out = json.dumps(out, ensure_ascii=False, indent=2)
        blocks.append(f"### Example {n}\nInput:\n{inp}\nOutput:\n{out}")
    return ("## Examples\n" + "\n\n".join(blocks)) if blocks else ""


def role_label(protocol_data: dict[str, Any], role: str) -> str:
    """How the protocol names a role in prompts (`subject` -> `clinician`)."""
    return protocol_data.get("speaker_roles", {}).get(role, role)
