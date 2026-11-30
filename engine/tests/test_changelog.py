import importlib.metadata
import re

import pytest

from onolys_engine import ChangelogEntry, changelog, engine_version
from onolys_engine.public import _CHANGELOG_TEXT

pytestmark = pytest.mark.unit

_HEADING = re.compile(r"^## engine-v(\d+) — \d{4}-\d{2}-\d{2}$")


def _headings() -> list[str]:
    return [ln for ln in _CHANGELOG_TEXT().splitlines() if ln.startswith("## ")]


def test_headings_match_format_and_descend():
    versions = []
    for heading in _headings():
        m = _HEADING.match(heading)
        assert m, heading
        versions.append(int(m.group(1)))
    assert versions == sorted(set(versions), reverse=True)


def test_lines_are_tagged():
    for ln in _CHANGELOG_TEXT().splitlines():
        if ln.startswith("- "):
            assert ln.startswith(("- [Engine] ", "- [Protocol] ")), ln


def test_newest_matches_package_minor():
    minor = int(importlib.metadata.version("onolys-engine").split(".")[1])
    assert changelog()[0].version == minor
    assert engine_version() == minor == 4


def test_changelog_parses_entries():
    entries = changelog()
    assert [e.version for e in entries] == [4, 3, 2, 1]
    assert entries[0] == ChangelogEntry(
        4,
        "2026-11-30",
        [("Engine", "public MAX_CHANGE_GOAL_CHARS (4000)")],
    )
    assert entries[1] == ChangelogEntry(
        3,
        "2026-11-29",
        [
            ("Engine", "segment.parts step"),
            ("Engine", "combos table + pipeline load check (segment x coder)"),
            ("Engine", "public build_volleys, merge_codes, segment_params"),
        ],
    )
    assert entries[2] == ChangelogEntry(
        2,
        "2026-11-29",
        [
            (
                "Engine",
                "Report no longer carries method.citation or not_official_miti_coding; "
                "checks.client_speaks_first and the reflection_before_client_speech warning removed.",
            ),
            (
                "Engine",
                "Method limits no longer end with the not-official-coding line; "
                "limits are exactly the report.yaml list.",
            ),
        ],
    )
    assert entries[3].lines == [("Engine", "Baseline: revamp engine (tag engine-v1).")]


def test_max_change_goal_chars_exported():
    from onolys_engine import MAX_CHANGE_GOAL_CHARS

    assert MAX_CHANGE_GOAL_CHARS == 4000
