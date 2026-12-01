"""The synthetic session, speaker map, engine result and golden report in
`evaluations/miti/fixtures/evaluation/`."""

import json
from typing import Any

from onolys_engine.constants import EVALUATIONS_DIR

MITI = EVALUATIONS_DIR / "miti"
SHARED = EVALUATIONS_DIR / "shared"
FIXTURES = MITI / "fixtures" / "evaluation"
REPORT_SCHEMA = SHARED / "schemas" / "report.schema.json"
RESULT_SCHEMA = SHARED / "schemas" / "miti-result.schema.json"


def load(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))
