"""Tone lint driven by the evaluation's banned list; every static report string passes it."""

import pytest

from onolys_engine.constants import EVALUATIONS_DIR
from onolys_engine.models.report_config import load_report_config
from onolys_engine.scoring.tone import ToneRules

pytestmark = pytest.mark.unit

REPORT_YAML = EVALUATIONS_DIR / "miti" / "report.yaml"


@pytest.fixture(scope="module")
def rules():
    return load_report_config(REPORT_YAML).tone


def test_evaluation_has_banned_phrases_and_patterns(rules):
    assert len(rules.phrases) >= 6
    assert rules.patterns


def test_each_banned_phrase_is_flagged(rules):
    for ph in rules.phrases:
        hits = rules.lint(f"Here we note: {ph} in this part.")
        assert hits, ph
        assert hits[0].rule == ph


def test_phrase_flagged_case_insensitive_and_whole_word(rules):
    assert rules.lint("That was INCORRECT.")
    assert not rules.lint("A badger and incorrectness are not whole-word matches")


def test_second_person_verdicts_flagged(rules):
    for s in ["You are wrong about this.", "You missed the reflection.",
              "You should have asked more.", "You failed to explore it.", "Your mistake was timing."]:
        assert rules.lint(s), s


def test_clean_strings_pass(rules):
    for s in ["Onolys reads this as a 2 because the opening shows little partnership.",
              "Onolys disagrees, here's why", "", "The clinician asked an open question."]:
        assert rules.lint(s) == [], s


def test_violation_never_echoes_text(rules):
    hits = rules.lint("zzsecretzz incorrect")
    assert all("zzsecretzz" not in repr(h) for h in hits)


def test_custom_rules_and_bad_spec():
    r = ToneRules.from_spec({"phrases": ["nope"], "patterns": [r"\bdo it again\b"]})
    assert r.lint("well, NOPE") and r.lint("do it again") and not r.lint("fine")
    with pytest.raises(ValueError, match="bad regex"):
        ToneRules.from_spec({"phrases": [], "patterns": ["("]})
    with pytest.raises(ValueError, match="phrases"):
        ToneRules.from_spec({"phrases": "nope"})
    with pytest.raises(ValueError, match="mapping"):
        ToneRules.from_spec(None)


def test_every_static_report_string_passes_the_lint(rules):
    cfg = load_report_config(REPORT_YAML)
    strings = cfg.static_strings()
    assert cfg.headline in strings and cfg.method.statement in strings
    assert len(strings) >= 8
    assert [(s, rules.lint(s)) for s in strings if rules.lint(s)] == []
