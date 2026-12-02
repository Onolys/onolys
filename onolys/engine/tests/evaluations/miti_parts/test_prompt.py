"""The MITI Parts coding prompt is its own file: part rules only, no text that overrides others."""

import pytest

from onolys_engine import Engine
from onolys_engine.implementation.steps.common.prompt import instruction_variables, render

pytestmark = pytest.mark.unit


def test_part_prompt_has_no_override_or_quote_instructions():
    engine = Engine.load("miti-parts")
    template = (engine.folder / "prompts/code.md").read_text(encoding="utf-8")
    text = render(
        template, codes="", fewshot_code="", output_format="",
        **instruction_variables(engine.protocol().data),
    ).lower()
    assert "supersede" not in text and "earlier directions" not in text
    for word in ("quote", "rationale", "split"):
        assert word not in text
    assert "`parts` array" in text
