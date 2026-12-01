"""validate_rating, draft vs final. Code only; Issues carry no text."""

import copy
import json
import logging
from pathlib import Path

import pytest
from helpers.cards import valid_card
from helpers.logging import render

from onolys_api.app import create_app
from onolys_api.config import Settings
from onolys_api.constants import MAX_CARD_BYTES
from onolys_api.rating import validate as rating_mod
from onolys_api.rating.validate import Issue, is_no_rating, protocol_items, validate_rating

pytestmark = pytest.mark.unit


def ids(kind):
    return [i["id"] for i in protocol_items() if i["kind"] == kind]


@pytest.fixture
def full():
    return {
        "change_goal": "cut down drinking",
        "coded_span": {"from_s": 0, "to_s": 1200},
        "globals": {
            g: {"score": 3, "reason": "r", "example": {"at_s": 12, "text": "t"}}
            for g in ids("global")
        },
        "counts": {c: {"count": 2, "note": "n"} for c in ids("count")},
        "notes": "some notes",
    }


def codes(issues):
    return {(i.path, i.code) for i in issues}


def test_full_card_valid_draft_and_final(full):
    assert validate_rating(full, False) == []
    assert validate_rating(full, True) == []
    assert not is_no_rating(full)


def test_partial_two_globals_valid():
    g = ids("global")[:2]
    card = {"change_goal": "x", "globals": {k: {"score": 4} for k in g}}
    assert validate_rating(card, True) == []
    assert not is_no_rating(card)


def test_all_null_valid_and_no_rating(full):
    card = {"change_goal": "x", "globals": {g: {"score": None} for g in ids("global")},
            "counts": {c: {"count": None} for c in ids("count")}, "notes": ""}
    assert validate_rating(card, True) == []
    assert is_no_rating(card)
    assert is_no_rating({"change_goal": "x"})
    assert is_no_rating({"change_goal": "x", "notes": "   "})
    assert not is_no_rating({"notes": "hello"})
    assert not is_no_rating({"counts": {ids("count")[0]: {"count": 0}}})


def test_over_limit(full):
    g, c = ids("global")[0], ids("count")[0]
    ok = copy.deepcopy(full)
    ok["globals"][g]["reason"] = "a" * 1000
    ok["globals"][g]["example"]["text"] = "a" * 1000
    ok["counts"][c]["note"] = "a" * 1000
    ok["notes"] = "a" * 3000
    assert validate_rating(ok, True) == []
    bad = copy.deepcopy(ok)
    bad["globals"][g]["reason"] += "a"
    bad["globals"][g]["example"]["text"] += "a"
    bad["notes"] += "a"
    assert codes(validate_rating(bad, False)) == {
        (f"globals/{g}/reason", "too_long"),
        (f"globals/{g}/example/text", "too_long"),
        ("notes", "too_long"),
    }
    bad["counts"][c]["note"] += "a"
    assert (f"counts/{c}/note", "too_long") in codes(validate_rating(bad, True))


@pytest.mark.parametrize("score", [0, 6, -1])
def test_out_of_range_score(score):
    g = ids("global")[0]
    got = validate_rating({"globals": {g: {"score": score}}}, False)
    assert codes(got) == {(f"globals/{g}/score", "out_of_range")}


def test_bad_score_and_count_types():
    g, c = ids("global")[0], ids("count")[0]
    got = validate_rating({"globals": {g: {"score": "3"}},
                                 "counts": {c: {"count": 1.5}}}, False)
    assert codes(got) == {(f"globals/{g}/score", "invalid_type"),
                          (f"counts/{c}/count", "invalid_type")}
    assert codes(validate_rating({"counts": {c: {"count": -1}}}, False)) == {
        (f"counts/{c}/count", "out_of_range")}
    assert codes(validate_rating({"globals": {g: {"score": True}}}, False)) == {
        (f"globals/{g}/score", "invalid_type")}


def test_unknown_keys():
    g, c = ids("global")[0], ids("count")[0]
    got = codes(validate_rating({
        "bogus": 1,
        "globals": {"nope": {"score": 3}, c: {"score": 3}, g: {"extra": 1}},
        "counts": {"nope2": {"count": 1}, g: {"count": 1}},
    }, False))
    assert got == {("bogus", "unknown_key"), ("globals/nope", "unknown_key"),
                   (f"globals/{c}", "unknown_key"), (f"globals/{g}/extra", "unknown_key"),
                   ("counts/nope2", "unknown_key"), (f"counts/{g}", "unknown_key")}


def test_bad_span():
    assert codes(validate_rating({"coded_span": {"from_s": 50, "to_s": 10}}, False)) == {
        ("coded_span", "order")}
    assert codes(validate_rating({"coded_span": {"from_s": -1, "to_s": 10}}, False)) == {
        ("coded_span/from_s", "out_of_range")}
    assert validate_rating({"coded_span": None}, False) == []
    assert validate_rating({"coded_span": {"from_s": 5, "to_s": 5}}, False) == []


def test_draft_empty_change_goal_passes_final_fails():
    for card in ({"change_goal": ""}, {"change_goal": "   "}, {}, {"change_goal": None}):
        assert validate_rating(card, False) == []
        assert codes(validate_rating(card, True)) == {("change_goal", "required")}


def test_not_an_object():
    assert codes(validate_rating([1], False)) == {("", "invalid_type")}
    assert codes(validate_rating(None, True)) == {("", "invalid_type")}


def test_issue_has_no_text():
    secret = "SECRET-PHI-TEXT"
    g = ids("global")[0]
    got = validate_rating({"globals": {g: {"score": 9, "reason": secret * 200}},
                                 secret: secret}, True)
    assert got and all(isinstance(i, Issue) for i in got)
    assert all(secret not in i.code and secret * 2 not in i.path for i in got)


def rendered(caplog):
    return "\n".join(render(r) for r in caplog.records)


def test_no_text_logged(caplog):
    secret = "SECRET-PHI-TEXT"
    g = ids("global")[0]
    card = {"change_goal": secret, "notes": secret,
            "globals": {g: {"score": 2, "reason": secret, "example": {"text": secret}}}}
    with caplog.at_level(logging.DEBUG, logger="onolys_engine"):
        validate_rating(card, True)
        validate_rating({"notes": secret * 1000, "globals": {g: {"score": 99}}}, False)
    assert caplog.records, "expected a validation log event"
    assert secret not in rendered(caplog)


# ---- Rating-card validation and schema ----


def validation_codes(obj, final):
    return {(i.path, i.code) for i in validate_rating(obj, final=final)}


@pytest.mark.parametrize("final", [False, True])
def test_size_cap_precedes_shape_and_final_issues(final):
    big = {"junk": "x" * MAX_CARD_BYTES}
    issues = [(i.path, i.code) for i in validate_rating(big, final)]
    assert issues == [
        ("", "too_large"), ("junk", "unknown_key"),
        *([("change_goal", "required")] if final else []),
    ]


def test_size_cap_counts_utf8_json_bytes_at_boundary():
    # change_goal is unbounded; only the total encoded card size limits it.
    base_size = rating_mod.card_size({"change_goal": ""})
    remaining = MAX_CARD_BYTES - base_size
    goal = "é" * (remaining // 2) + "x" * (remaining % 2)
    card_at_limit = {"change_goal": goal}
    assert rating_mod.card_size(card_at_limit) == MAX_CARD_BYTES
    assert validate_rating(card_at_limit, True) == []
    assert validation_codes({"change_goal": goal + "x"}, True) == {("", "too_large")}


def test_validate_draft_vs_final_change_goal():
    c = valid_card(change_goal="")
    assert validate_rating(c, final=False) == []
    assert ("change_goal", "required") in validation_codes(c, True)
    assert validate_rating(valid_card(), final=True) == []


def test_validate_issue_paths_carry_no_text():
    issues = validate_rating(valid_card(notes="SECRET" * 600), final=True)
    assert issues and all("SECRET" not in i.path + i.code for i in issues)


def test_validate_shape_rules():
    assert ("globals/cct/score", "out_of_range") in validation_codes({"globals": {"cct": {"score": 0}}}, False)
    assert ("globals/cct/score", "invalid_type") in validation_codes(
        {"globals": {"cct": {"score": True}}}, False
    )
    assert validate_rating({"globals": {"cct": {"score": None}}, "counts": {}}, final=False) == []
    assert ("coded_span", "order") in validation_codes({"coded_span": {"from_s": 5, "to_s": 1}}, False)
    assert validation_codes({"notes": "x" * 3001}, False) == {("notes", "too_long")}
    assert ("", "invalid_type") in validation_codes([], False)


def test_has_content_matches_engine_no_rating():
    for c in ({}, {"notes": " "}, valid_card(), {"counts": {"gi": {"count": 0}}}, {"notes": "n"}):
        assert rating_mod.has_content(c) is (not is_no_rating(c))


REPO = Path(__file__).resolve().parents[4]


def test_schema_is_the_published_rating_card_contract():
    """The generated contract file (what the web reads) is the schema the API validates against."""
    published = json.loads((REPO / "docs/contracts/public/rating-card.schema.json").read_text())
    assert rating_mod.rating_schema() == published
    assert not (Path(rating_mod.__file__).parent / "schemas/rating.local.schema.json").exists()


def test_schema_comes_from_the_engine_with_no_env_or_pack_lookup(monkeypatch, firestore_client):
    monkeypatch.setenv("PROTOCOLS_DIR", "/nonexistent")
    assert rating_mod.rating_schema()["properties"]
    create_app(Settings(env="test"))  # create_app reads it at startup


def test_card_valid_for_web_schema_is_accepted_by_api():
    """A card with globals/counts and reasons passes validation."""
    c = valid_card()
    assert validate_rating(c, final=True) == []
    assert validate_rating(c, final=False) == []
    # Unknown protocol item keys are rejected.
    bad = {**c, "globals": {"nope": {"score": 3}}}
    assert validate_rating(bad, final=False)


def test_rating_schema_is_built_from_the_engine_protocol_and_no_schema_file_ships():
    from helpers.engine_data import MITI_DIR
    from onolys_engine import Engine

    from onolys_api.rating.validate import build_rating_schema

    protocol = Engine.load("miti").protocol()
    schema = rating_mod.rating_schema()
    assert schema["properties"]["globals"]["properties"].keys() == {
        i["id"] for i in protocol.data["items"] if i["kind"] == "global"
    }
    assert not list(MITI_DIR.parents[1].rglob("rating.schema.json"))
    demo = {"id": "demo", "version": "1", "items": [
        {"id": "g1", "kind": "global", "scale": {"min": 1, "max": 3}},
        {"id": "c1", "kind": "count"},
    ]}
    built = build_rating_schema(demo)
    assert built["properties"]["globals"]["properties"]["g1"]["properties"]["score"]["maximum"] == 3
    assert list(built["properties"]["counts"]["properties"]) == ["c1"]
