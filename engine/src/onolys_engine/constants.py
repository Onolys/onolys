"""Engine constants: file names, folders and codes shared across modules."""

from pathlib import Path

PACKAGE_DIR = Path(__file__).parent
EVALUATIONS_DIR = PACKAGE_DIR / "evaluations"
PROTOCOLS_DIR = PACKAGE_DIR / "protocols"
PIPELINE_FILE = "pipeline.yaml"
PROTOCOL_FILE = "protocol.yaml"

# Pipeline entry key that selects a step, and the check steps `Engine.check_input` runs.
CHECK_STEP_PREFIX = "checks."

RUN_FAILED_CODE = "run_failed"
