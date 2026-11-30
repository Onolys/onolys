"""Combo load check: segment + coder + add-on must be a row of the combos table."""

import pytest
import yaml

from onolys_engine.errors import ConfigError
from onolys_engine.loader import load_pipeline

pytestmark = pytest.mark.unit

BATCH = {"prompt": "p.md", "fewshot": "f", "batch": {"volleys": 5}, "max_drop_rate": 0.1, "context_turns": 2}


VOLLEYS = {"use": "segment.volleys", "with": {"min_other_words": 3, "min_other_chars": 6,
                                              "break_on": ["question"]}}


def step(name, **with_):
    return {"use": name, "with": with_} if with_ else {"use": name}


def coder(addon=None):
    with_ = dict(BATCH)
    if addon is not None:
        with_["addon"] = addon
    return step("llm.code_batches", **with_)


def make(tmp_path, steps, rows=(), addons=None):
    combos = tmp_path / "combos"
    combos.mkdir()
    (combos / "combos.yaml").write_text(yaml.safe_dump(list(rows)))
    for name, text in (addons or {}).items():
        (combos / name).write_text(text, encoding="utf-8")
    pipe = tmp_path / "pipe"
    pipe.mkdir()
    (pipe / "pipeline.yaml").write_text(yaml.safe_dump({"steps": steps}))
    return pipe, combos


def row(segment, coder_name, addon):
    return {"segment": segment, "coder": coder_name, "addon": addon}


def test_allowed_triple_loads_and_exposes_addon_text(tmp_path):
    pipe, combos = make(
        tmp_path,
        [VOLLEYS, step("segment.parts"), coder("a.md")],
        [row("parts", "llm.code_batches", "a.md")],
        {"a.md": "extra words\n"},
    )
    pl = load_pipeline(pipe, combos)
    assert (pl.combo.combo.segment, pl.combo.combo.coder, pl.combo.combo.addon) == (
        "parts", "llm.code_batches", "a.md")
    assert pl.combo.addon_text == "extra words\n"


def test_no_addon_means_none_with_no_text(tmp_path):
    pipe, combos = make(
        tmp_path, [VOLLEYS, coder()], [row("volley", "llm.code_batches", "none")]
    )
    pl = load_pipeline(pipe, combos)
    assert pl.combo.combo.addon == "none"
    assert pl.combo.addon_text == ""


def test_addon_not_allowed_for_pair(tmp_path):
    pipe, combos = make(
        tmp_path, [VOLLEYS, coder("a.md")],
        [row("volley", "llm.code_batches", "none")], {"a.md": "x"},
    )
    with pytest.raises(ConfigError, match=r"volley.*llm\.code_batches.*a\.md.*allowed.*none"):
        load_pipeline(pipe, combos)


def test_missing_addon_file(tmp_path):
    pipe, combos = make(
        tmp_path, [VOLLEYS, coder("gone.md")],
        [row("volley", "llm.code_batches", "gone.md")],
    )
    with pytest.raises(ConfigError, match=r"gone\.md"):
        load_pipeline(pipe, combos)


def test_unlisted_pair(tmp_path):
    pipe, combos = make(tmp_path, [step("segment.parts"), coder()], [])
    with pytest.raises(ConfigError, match=r"parts.*llm\.code_batches"):
        load_pipeline(pipe, combos)


def test_coder_without_segment(tmp_path):
    pipe, combos = make(tmp_path, [coder()], [row("volley", "llm.code_batches", "none")])
    with pytest.raises(ConfigError, match=r"llm\.code_batches.*segment"):
        load_pipeline(pipe, combos)


def test_parts_before_volleys(tmp_path):
    pipe, combos = make(
        tmp_path, [step("segment.parts"), VOLLEYS, coder()],
        [row("parts", "llm.code_batches", "none")],
    )
    with pytest.raises(ConfigError, match=r"segment\.parts.*segment\.volleys"):
        load_pipeline(pipe, combos)


def test_two_coders(tmp_path):
    pipe, combos = make(
        tmp_path, [VOLLEYS, coder(), coder()],
        [row("volley", "llm.code_batches", "none")],
    )
    with pytest.raises(ConfigError, match=r"more than one coder.*llm\.code_batches"):
        load_pipeline(pipe, combos)


def test_no_coder_is_not_checked(tmp_path):
    pipe, combos = make(tmp_path, [VOLLEYS], [])
    assert load_pipeline(pipe, combos).combo is None


def test_real_pipelines_still_load():
    from onolys_engine.constants import EVALUATIONS_DIR

    for name in ("miti", "oneshot-single", "oneshot-split"):
        assert load_pipeline(EVALUATIONS_DIR / name).combo is not None, name


def test_real_parts_with_code_batches_fails_naming_pair(tmp_path):
    pipe, _ = make(tmp_path, [VOLLEYS, step("segment.parts"), coder()], [])
    with pytest.raises(ConfigError, match=r"parts.*llm\.code_batches"):
        load_pipeline(pipe)
