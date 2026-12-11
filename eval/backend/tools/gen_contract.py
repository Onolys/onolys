"""Write the browser's OpenAPI contract to stdout without credentials or services."""

import json

from onolys_api.utils.constants import MAX_UPLOAD_BYTES
from onolys_eval.constants import LINE_TABLE_EVALUATION
from onolys_eval.gold import GLOBAL_IDS
from onolys_eval.metrics.lines import MULTI, NO_LINE_OUTPUT, NONE

from onolys_eval_backend.app import create_app
from onolys_eval_backend.config import EvalConfig
from onolys_eval_backend.constants import (
    ACTIVE_RUN_STATE_VALUES,
    MAX_COMPARE_RUNS,
    MAX_GOLD_BYTES,
    MAX_UNITS,
    SUBMISSION_START_TIMEOUT_MS,
    TERMINAL_RUN_STATE_VALUES,
)
from onolys_eval_backend.runs.error_catalog import RUN_ERROR_CATALOG


def document() -> dict:
    config = EvalConfig(
        auth_project="demo-openapi",
        allowed_emails=frozenset({"nobody@example.invalid"}),
        environment="local",
        project="demo-openapi",
        region="local",
        datasets_bucket="demo-openapi",
        uid_hmac_key="offline-placeholder",
        tasks_queue="unused",
        tasks_sa="unused",
        worker_url="https://worker.example.invalid",
        task_audience="https://worker.example.invalid",
        default_preset="unused",
        routes_file="unused",
        max_per_provider=1,
    )
    schema = create_app(config).openapi()
    schema["paths"] = {
        path: methods for path, methods in schema["paths"].items() if path.startswith("/v1/")
    }
    schema["x-eval-web"] = {
        "ACTIVE_RUN_STATES": ACTIVE_RUN_STATE_VALUES,
        "TERMINAL_RUN_STATES": TERMINAL_RUN_STATE_VALUES,
        "MAX_UNITS": MAX_UNITS,
        "SUBMISSION_START_TIMEOUT_MS": SUBMISSION_START_TIMEOUT_MS,
        "MAX_COMPARE_COMBOS": MAX_COMPARE_RUNS,
        "MAX_UPLOAD_BYTES": MAX_UPLOAD_BYTES,
        "MAX_GOLD_BYTES": MAX_GOLD_BYTES,
        "LINE_NONE": NONE,
        "LINE_MULTI": MULTI,
        "LINE_TABLE_EVALUATION": LINE_TABLE_EVALUATION,
        "NO_LINE_OUTPUT": NO_LINE_OUTPUT,
        "GLOBAL_RATING_IDS": GLOBAL_IDS,
        "ERROR_CATALOG": RUN_ERROR_CATALOG,
    }
    return schema


if __name__ == "__main__":
    print(json.dumps(document(), indent=2, sort_keys=True))
