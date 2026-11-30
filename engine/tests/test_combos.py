"""The combos table and add-on file lookup."""

import pytest
import yaml

from onolys_engine.combos import Combo, addon_path, load_combos
from onolys_engine.errors import ConfigError

pytestmark = pytest.mark.unit


def test_real_table_has_volley_and_part_rows():
    assert load_combos() == [
        Combo("volley", "llm.code_batches", "none"),
        Combo("volley", "llm.oneshot", "none"),
        Combo("parts", "llm.code_batches", "segment-parts.md"),
    ]


def test_load_from_a_given_folder(tmp_path):
    rows = [{"segment": "parts", "coder": "code.x", "addon": "a.md"}]
    (tmp_path / "combos.yaml").write_text(yaml.safe_dump(rows))
    assert load_combos(tmp_path) == [Combo("parts", "code.x", "a.md")]


def test_addon_path_returns_the_file(tmp_path):
    (tmp_path / "a.md").write_text("extra words\n", encoding="utf-8")
    assert addon_path("a.md", tmp_path) == tmp_path / "a.md"


def test_missing_addon_file_raises(tmp_path):
    with pytest.raises(ConfigError, match="nope.md"):
        addon_path("nope.md", tmp_path)


def test_bad_segment_raises(tmp_path):
    (tmp_path / "combos.yaml").write_text(
        yaml.safe_dump([{"segment": "x", "coder": "c", "addon": "none"}])
    )
    with pytest.raises(ConfigError, match="segment"):
        load_combos(tmp_path)


@pytest.mark.parametrize("name", ["../a.md", "sub/a.md", "/etc/passwd", "..", "a\\b.md"])
def test_addon_path_rejects_separators_and_escapes(tmp_path, name):
    (tmp_path / "a.md").write_text("x", encoding="utf-8")
    with pytest.raises(ConfigError):
        addon_path(name, tmp_path)
