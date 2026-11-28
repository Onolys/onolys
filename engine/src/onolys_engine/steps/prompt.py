"""Prompt text: templates with `{{placeholders}}` rendered by Jinja2 from the protocol.

Templates are read as written, so a prompt file has no trailing newline when the rendered text
must not end with one (`keep_trailing_newline` keeps whatever the file has).
"""

import json
from pathlib import Path
from typing import Any

from jinja2 import Environment, StrictUndefined

_ENV = Environment(undefined=StrictUndefined, keep_trailing_newline=True, autoescape=False)


def render(template: str, **variables: Any) -> str:
    """Fill `{{name}}` placeholders; an unknown placeholder raises (`StrictUndefined`)."""
    return _ENV.from_string(template).render(**variables)


def read(folder: Path, name: str) -> str:
    return (folder / name).read_text(encoding="utf-8")


def instruction_variables(protocol_data: dict[str, Any], kind: str) -> dict[str, str]:
    """Shared rules and output wording for a prompt; missing fragments stay undefined."""
    instructions = protocol_data.get("instructions", {})
    names = {f"{kind}_rules": f"{kind}_rules", "output_format": f"{kind}_output_format"}
    return {key: instructions[name] for key, name in names.items() if name in instructions}


def items_of(protocol_data: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    return [i for i in protocol_data["items"] if i["kind"] == kind]


def codes_block(protocol_data: dict[str, Any]) -> str:
    lines = ["## Codes"]
    for item in items_of(protocol_data, "count"):
        lines.append(f"- {item['id']} ({item['label']}): {' '.join(item['definition'].split())}")
        for ex in item.get("examples", []):
            lines.append(f'    - example: "{ex}"')
    return "\n".join(lines)


def globals_block(protocol_data: dict[str, Any]) -> str:
    lines = ["## Globals"]
    for item in items_of(protocol_data, "global"):
        s = item["scale"]
        lines.append(
            f"- {item['id']} ({item['label']}), scale {s['min']}-{s['max']}, default "
            f"{s['default']}: {' '.join(item['definition'].split())}"
        )
    return "\n".join(lines)


def items_block(protocol_data: dict[str, Any]) -> str:
    lines = ["## Items"] + [
        f"- {i['id']} ({i['label']}, {i['kind']})" for i in protocol_data["items"]
    ]
    return "\n".join(lines)


def fewshot_block(source: str, wrap_volleys: bool = False) -> str:
    """Few-shot examples from a JSON list of `{input, output}`; `wrap_volleys` puts each side in
    a `{"volleys": [...]}` object, as the code prompt's replies are shaped."""
    raw = json.loads(source)
    blocks = []
    for n, ex in enumerate(raw, 1):
        if not isinstance(ex, dict) or "input" not in ex or "output" not in ex:
            continue
        inp, out = ex["input"], ex["output"]
        if wrap_volleys:
            inp, out = {"volleys": [inp]}, {"volleys": [out]}
        inp = json.dumps(inp, ensure_ascii=False, indent=2)
        out = json.dumps(out, ensure_ascii=False, indent=2)
        blocks.append(f"### Example {n}\nInput:\n{inp}\nOutput:\n{out}")
    return ("## Examples\n" + "\n\n".join(blocks)) if blocks else ""


def role_label(protocol_data: dict[str, Any], role: str) -> str:
    """How the protocol names a role in prompts (`subject` -> `clinician`)."""
    return protocol_data.get("speaker_roles", {}).get(role, role)
