"""The synthetic session, speaker map, engine result and golden report in
`config/evaluations/miti/fixtures/evaluation/` (shipped) and `tests/fixtures/miti/evaluation/`."""

import json
from pathlib import Path
from typing import Any

from onolys_engine.implementation.utils.constants import EVALUATIONS_DIR, SCHEMAS_DIR, SHARED_DIR

MITI = EVALUATIONS_DIR / "miti"
SHARED = SHARED_DIR
FIXTURES = MITI / "fixtures" / "evaluation"  # shipped runtime trio
TEST_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "miti"
REPORT_SCHEMA = SCHEMAS_DIR / "report.schema.json"
RESULT_SCHEMA = SCHEMAS_DIR / "miti-result.schema.json"


def load(name: str) -> Any:
    path = TEST_FIXTURES / "evaluation" / name
    if not path.is_file():
        path = FIXTURES / name
    return json.loads(path.read_text(encoding="utf-8"))
