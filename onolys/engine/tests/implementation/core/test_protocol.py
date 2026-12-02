"""The protocol loader and the shipped MITI 4.2.1 protocol data."""

import re

import pytest
import yaml
from pydantic import ValidationError

from onolys_engine.implementation.core.protocol import load_protocol
from onolys_engine.implementation.core.request import ProtocolInfo
from onolys_engine.implementation.scoring.formulas import names
from onolys_engine.implementation.scoring.provenance import hash_files
from onolys_engine.implementation.utils.constants import PROTOCOLS_DIR, SHARED_DIR

pytestmark = pytest.mark.unit

GLOBALS = ["cct", "sst", "partnership", "empathy"]
CODES = ["gi", "persuade", "persuade_permission", "question", "sr", "cr", "affirm",
         "seek_collab", "emphasize_autonomy", "confront"]


def write_protocol(root, items, extra=None):
    folder = root / "p-1"
    (folder / "definitions").mkdir(parents=True)
    data = {"id": "p", "version": 1, "items": items, **(extra or {})}
    (folder / "protocol.yaml").write_text(yaml.safe_dump(data))
    return folder


# --- the loader ---------------------------------------------------------------------------


def test_definitions_and_examples_are_read_from_markdown(tmp_path):
    folder = write_protocol(tmp_path, [{"id": "a", "kind": "count", "label": "A"},
                                       {"id": "b", "kind": "count", "label": "B"}])
    (folder / "definitions/a.md").write_text(
        "  First line.\nSecond line.\n\n## Examples\n- one (p. 1)\n- two\nnot a bullet\n"
    )
    (folder / "definitions/b.md").write_text("Only a definition.\n")
    info = load_protocol("p-1", tmp_path)
    a, b = info.data["items"]
    assert a["definition"] == "First line.\nSecond line."
    assert a["examples"] == ["one (p. 1)", "two"]
    assert b["definition"] == "Only a definition." and b["examples"] == []


def test_protocol_info_carries_id_string_version_and_data(tmp_path):
    folder = write_protocol(tmp_path, [{"id": "a", "kind": "count", "label": "A"}])
    (folder / "definitions/a.md").write_text("d")
    info = load_protocol("p-1", tmp_path)
    assert isinstance(info, ProtocolInfo) and (info.id, info.version) == ("p", "1")
    assert type(info.data["version"]) is int
    assert info.data == {
        "id": "p",
        "version": 1,
        "items": [{"id": "a", "kind": "count", "label": "A", "definition": "d", "examples": []}],
        "instructions": {},
        "fewshot": {},
    }


def test_protocol_rejects_a_top_level_typo_before_loading_definitions(tmp_path):
    write_protocol(tmp_path, [{"id": "a", "kind": "count", "label": "A"}], {"summmaries": []})
    with pytest.raises(ValidationError, match="summmaries"):
        load_protocol("p-1", tmp_path)


def test_a_missing_definition_file_is_an_error(tmp_path):
    write_protocol(tmp_path, [{"id": "a", "kind": "count", "label": "A"}])
    with pytest.raises(FileNotFoundError):
        load_protocol("p-1", tmp_path)


def test_hash_covers_the_protocol_file_and_every_definition(tmp_path):
    folder = write_protocol(tmp_path, [{"id": "a", "kind": "count", "label": "A"}])
    (folder / "definitions/a.md").write_text("d")
    first = load_protocol("p-1", tmp_path).hash
    assert first == hash_files([folder / "protocol.yaml", folder / "definitions/a.md"])
    (folder / "definitions/a.md").write_text("d2")
    assert load_protocol("p-1", tmp_path).hash != first


# --- the shipped protocol -----------------------------------------------------------------


@pytest.fixture(scope="module")
def miti():
    return load_protocol("miti-4.2.1")


def item(miti, iid):
    return next(i for i in miti.data["items"] if i["id"] == iid)


def test_loads_with_every_item(miti):
    assert (miti.id, miti.version, miti.data["pack_format"]) == ("miti", "4.2.1", "0.0.1")
    assert [i["id"] for i in miti.data["items"] if i["kind"] == "global"] == GLOBALS
    assert [i["id"] for i in miti.data["items"] if i["kind"] == "count"] == CODES
    assert miti.data["speaker_roles"] == {"subject": "clinician", "other": "client"}


def test_committed_protocol_preserves_yaml_data(miti):
    path = PROTOCOLS_DIR / "miti-4.2.1" / "protocol.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert list(miti.data) == [*raw, "instructions", "fewshot"]
    for key in raw.keys() - {"items"}:
        assert miti.data[key] == raw[key]
    assert [
        {key: value for key, value in entry.items() if key not in {"definition", "examples"}}
        for entry in miti.data["items"]
    ] == raw["items"]


def test_hash_is_stable_across_loads(miti):
    again = load_protocol("miti-4.2.1")
    assert again.hash == miti.hash and len(miti.hash) == 16
    folder = PROTOCOLS_DIR / "miti-4.2.1"
    assert miti.hash == hash_files(
        [folder / "protocol.yaml", *sorted((folder / "definitions").glob("*.md")),
         *sorted((folder / "instructions").glob("*.md")),
         *sorted(p for p in (folder / "fewshot").glob("*")
                 if p.is_file() and p.suffix in {".json", ".md"})]
    )


def test_every_item_has_a_definition_file_and_no_file_is_unused(miti):
    folder = PROTOCOLS_DIR / "miti-4.2.1" / "definitions"
    assert {p.stem for p in folder.glob("*.md")} == {i["id"] for i in miti.data["items"]}
    assert all(i["definition"].strip() for i in miti.data["items"])


def test_definitions_cite_manual_pages(miti):
    for it in miti.data["items"]:
        assert re.search(r"manual p+\. ?\d+", it["definition"], re.I), it["id"]


def test_globals_have_a_scale_and_evidence_minimum(miti):
    for g in GLOBALS:
        it = item(miti, g)
        assert it["scale"] == {"min": 1, "max": 5, "default": 3} and it["evidence_min"] >= 1


def test_global_definitions_render_their_levels_as_anchors(miti):
    levels = miti.data["levels"]
    assert set(levels) == set(GLOBALS)
    for global_id, descriptions in levels.items():
        assert all(type(level) is int for level in descriptions)
        assert list(descriptions) == [1, 2, 3, 4, 5]
        definition = item(miti, global_id)["definition"]
        anchors = re.search(r"Anchors\s+\(manual pp\. \d+-\d+\): (.+)", definition, re.S)[1]
        expected = "; ".join(f"{level} {descriptions[level]}" for level in range(1, 6))
        assert anchors.startswith(expected + ".")


def test_every_cap_cites_a_manual_page(miti):
    caps = [(i["id"], c) for i in miti.data["items"] for c in i.get("caps", [])]
    assert caps, "manual p. 4 states a ceiling for a 5 with prominent poor practice"
    for iid, cap in caps:
        assert cap["when"] == "poor_practice_cited" and cap["max"] == 4
        assert re.search(r"manual p\. ?\d+", cap["source"]), iid
    assert all(item(miti, iid)["kind"] == "global" for iid, _ in caps)


def test_rules(miti):
    assert miti.data["rules"] == [
        {"kind": "one_code_per_utterance"},
        {"kind": "max_per_unit", "unit": "volley", "code": "any", "n": 1},
        {"kind": "exclusive_group", "unit": "volley", "codes": ["sr", "cr"], "precedence": ["cr", "sr"]},
        {"kind": "exclusive_group", "unit": "volley", "codes": ["persuade_permission", "persuade"],
         "precedence": ["persuade_permission", "persuade"]},
    ]


def test_rules_only_name_known_count_items(miti):
    counts = {i["id"] for i in miti.data["items"] if i["kind"] == "count"}
    for rule in miti.data["rules"]:
        assert set(rule.get("codes", [])) <= counts
        if rule.get("code", "any") != "any":
            assert rule["code"] in counts


SUMMARIES = {
    "technical": ("(cct+sst)/2", 3, 4),
    "relational": ("(partnership+empathy)/2", 3.5, 4),
    "pct_cr": ("cr/(sr+cr)", 0.4, 0.5),
    "reflection_question_ratio": ("(sr+cr)/question", 1, 2),
}


def test_summaries_match_the_manual_and_use_only_known_ids(miti):
    by_id = {s["id"]: s for s in miti.data["summaries"]}
    for sid, (expr, fair, good) in SUMMARIES.items():
        assert by_id[sid]["expr"] == expr
        assert by_id[sid]["reference"] == {"fair": fair, "good": good, "direction": "higher_better"}
    assert by_id["total_mia"]["expr"] == "seek_collab+affirm+emphasize_autonomy"
    assert by_id["total_mina"]["expr"] == "confront+persuade"
    assert "reference" not in by_id["total_mia"] and "reference" not in by_id["total_mina"]
    ids = {i["id"] for i in miti.data["items"]}
    for s in by_id.values():
        assert names(s["expr"]) <= ids


def test_report_layout_only_lists_known_ids(miti):
    layout = yaml.safe_load((SHARED_DIR / "report.yaml").read_text())
    known = {i["id"] for i in miti.data["items"]} | {s["id"] for s in miti.data["summaries"]}
    for section in layout["sections"]:
        assert set(section.get("items") or []) <= known, section["id"]
    listed = {x for s in layout["sections"] for x in s.get("items") or []}
    assert set(GLOBALS + CODES) <= listed
