"""The pipeline engine reproduces the MITI behaviour captured before the refactor: the requests
sent to the model, the cache warm-up order, the masked report and the aggregate."""

import json

import pytest
from helpers.equivalence import (
    CASES,
    baseline,
    baseline_normalized,
    baseline_warm_up,
    masked,
    received_normalized,
    run_case,
    warm_up,
)
from jsonschema import Draft202012Validator

from onolys_engine.constants import EVALUATIONS_DIR, PACKAGE_DIR

pytestmark = pytest.mark.unit

REPO = PACKAGE_DIR.parents[2]
SCHEMAS = {
    "report": EVALUATIONS_DIR / "miti" / "schemas" / "report.schema.json",
    "local": REPO / "api" / "src" / "onolys_api" / "schemas" / "report.local.schema.json",
}


@pytest.mark.parametrize("case", CASES)
async def test_requests_match_the_baseline(case, tmp_path):
    _, client = await run_case(case, tmp_path)
    assert received_normalized(client) == baseline_normalized(case)


@pytest.mark.parametrize("case", CASES)
async def test_code_calls_wait_for_the_first_one(case, tmp_path):
    _, client = await run_case(case, tmp_path)
    assert warm_up(client) == baseline_warm_up(case)


@pytest.mark.parametrize("case", CASES)
async def test_report_and_aggregate_match_the_baseline(case, tmp_path):
    result, _ = await run_case(case, tmp_path)
    want = baseline(case)
    assert masked(result.output) == masked(want["report"])
    assert json.loads(json.dumps(result.artifacts["code"]["aggregate"])) == want["aggregate"]


@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("schema", SCHEMAS)
async def test_report_validates_against_the_unchanged_schemas(case, schema, tmp_path):
    result, _ = await run_case(case, tmp_path)
    validator = Draft202012Validator(json.loads(SCHEMAS[schema].read_text("utf-8")))
    assert list(validator.iter_errors(result.output)) == []
