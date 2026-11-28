"""The synthetic session, speaker map, engine result and golden reports in
`evaluations/miti/fixtures/evaluation/`."""

import json
from pathlib import Path
from typing import Any

from onolys_engine.constants import EVALUATIONS_DIR

MITI = EVALUATIONS_DIR / "miti"
FIXTURES = MITI / "fixtures" / "evaluation"
REPORT_SCHEMA = MITI / "schemas" / "report.schema.json"
RESULT_SCHEMA = MITI / "schemas" / "miti-result.schema.json"
API_LOCAL_SCHEMA = (
    Path(__file__).resolve().parents[3] / "api/src/onolys_api/schemas/report.local.schema.json"
)
REPORT_NAMES = ("report_full", "report_partial", "report_no_rating")


def load(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))
