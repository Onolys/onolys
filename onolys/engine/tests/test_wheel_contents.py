"""What the wheel ships: only the runtime fixtures, no test data, no dev writers."""

from pathlib import Path

import pytest

from onolys_engine.implementation.utils.constants import PACKAGE_DIR

pytestmark = pytest.mark.unit
RUNTIME_FIXTURES = {
    "config/evaluations/miti/fixtures/evaluation/transcript.json",
    "config/evaluations/miti/fixtures/evaluation/miti_result.json",
    "config/evaluations/miti/fixtures/evaluation/report_no_rating.json",
}
ENGINE = Path(__file__).resolve().parents[1]


def test_packaged_fixtures_are_only_the_runtime_trio():
    shipped = {
        p.relative_to(PACKAGE_DIR).as_posix()
        for p in PACKAGE_DIR.rglob("*")
        if p.is_file() and "fixtures" in p.relative_to(PACKAGE_DIR).parts
    }
    assert shipped == RUNTIME_FIXTURES


def test_shipped_modules_have_no_main_blocks():
    offenders = [
        p.relative_to(PACKAGE_DIR).as_posix()
        for p in PACKAGE_DIR.rglob("*.py")
        if "__main__" in p.read_text(encoding="utf-8")
    ]
    assert offenders == []


def test_schema_writer_lives_in_tools():
    assert (ENGINE / "tools" / "write_schemas.py").is_file()
