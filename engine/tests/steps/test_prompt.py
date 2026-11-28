"""Prompt rendering: Jinja2 with `StrictUndefined`, read as written."""

import json

import pytest
from helpers.demo import DEMO_DATA
from jinja2 import UndefinedError

from onolys_engine.steps import prompt

pytestmark = pytest.mark.unit


def test_placeholders_are_filled():
    assert prompt.render("a {{x}} b {{ y }}", x="1", y="2") == "a 1 b 2"


def test_an_unknown_placeholder_raises():
    with pytest.raises(UndefinedError):
        prompt.render("hello {{nope}}", x=1)


def test_a_trailing_newline_is_kept_and_none_is_added():
    assert prompt.render("text\n") == "text\n"
    assert prompt.render("text") == "text"


def test_values_are_not_html_escaped():
    assert prompt.render("{{x}}", x='<"&>') == '<"&>'


def test_codes_block_lists_count_items_with_examples():
    text = prompt.codes_block(DEMO_DATA)
    assert text.startswith("## Codes\n- a (A): d\n    - example: \"x\"\n- b (B): d")
    assert "g1" not in text


def test_globals_and_items_blocks():
    assert "- g1 (Global one), scale 1-5, default 3: d" in prompt.globals_block(DEMO_DATA)
    items = prompt.items_block(DEMO_DATA)
    assert "- g1 (Global one, global)" in items and "- c (C, count)" in items


def test_role_label_falls_back_to_the_role():
    assert prompt.role_label(DEMO_DATA, "subject") == "clinician"
    assert prompt.role_label({}, "subject") == "subject"


def test_fewshot_block(tmp_path):
    shots = [{"input": {"a": 1}, "output": {"b": 2}}, {"bad": 1}]
    (tmp_path / "f.json").write_text(json.dumps(shots))
    plain = prompt.fewshot_block(prompt.read(tmp_path, "f.json"))
    assert plain.startswith("## Examples\n### Example 1\nInput:\n{") and "Example 2" not in plain
    wrapped = prompt.fewshot_block(prompt.read(tmp_path, "f.json"), wrap_volleys=True)
    assert '"volleys"' in wrapped
    (tmp_path / "e.json").write_text("[]")
    assert prompt.fewshot_block(prompt.read(tmp_path, "e.json")) == ""
