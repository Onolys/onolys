import importlib.metadata
import re

import pytest

from onolys_engine import ChangelogEntry, changelog, engine_version
from onolys_engine.public import _changelog_text

pytestmark = pytest.mark.unit

_HEADING = re.compile(r"^## engine-v(\d+) — \d{4}-\d{2}-\d{2}$")


def _headings() -> list[str]:
    return [ln for ln in _changelog_text().splitlines() if ln.startswith("## ")]


def test_headings_match_format_and_descend():
    versions = []
    for heading in _headings():
        m = _HEADING.match(heading)
        assert m, heading
        versions.append(int(m.group(1)))
    assert versions == sorted(set(versions), reverse=True)


def test_lines_are_tagged():
    for ln in _changelog_text().splitlines():
        if ln.startswith("- "):
            assert ln.startswith(("- [Engine] ", "- [Protocol] ")), ln


def test_newest_matches_package_minor():
    minor = int(importlib.metadata.version("onolys-engine").split(".")[1])
    assert changelog()[0].version == minor
    assert engine_version() == minor


def test_changelog_parses_entries():
    entries = {entry.version: entry for entry in changelog()}
    v8, v7, v6, v5, v4, v3, v2, v1 = (entries[version] for version in range(8, 0, -1))
    assert [tag for tag, _ in v8.lines] == ["Engine"]
    assert v7.version == 7
    assert [tag for tag, _ in v7.lines] == ["Engine", "Protocol"]
    assert v6.version == 6
    assert [tag for tag, _ in v6.lines] == ["Engine", "Protocol"]
    assert v5 == ChangelogEntry(
        5,
        "2026-11-30",
        [
            ("Engine", "Add the miti-parts evaluation and part-ID coding in llm.code_batches."),
            ("Engine", "Fail the miti-parts session when a repeated run exhausts its coding retries."),
            ("Engine", "Require a batch mapping keyed by volleys or parts."),
            ("Engine", "Ignore uncoded instances when splitting volleys on reflections."),
            ("Protocol", "Add segment-parts.md and generate part-ID few-shot replies from existing examples."),
        ],
    )
    assert v4 == ChangelogEntry(
        4,
        "2026-11-30",
        [("Engine", "public MAX_CHANGE_GOAL_CHARS (4000)")],
    )
    assert v3 == ChangelogEntry(
        3,
        "2026-11-29",
        [
            ("Engine", "segment.parts step"),
            ("Engine", "combos table + pipeline load check (segment x coder)"),
            ("Engine", "public build_volleys, merge_codes, segment_params"),
        ],
    )
    assert v2 == ChangelogEntry(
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
    assert v1 == ChangelogEntry(
        1, "2026-11-29", [("Engine", "Baseline: revamp engine (tag engine-v1).")],
    )


def test_max_change_goal_chars_exported():
    from onolys_engine import MAX_CHANGE_GOAL_CHARS

    assert MAX_CHANGE_GOAL_CHARS == 4000
