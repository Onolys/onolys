"""Persisted names, limits and bounded worker execution policy."""

from typing import Literal

from onolys_engine import MODEL_KINDS
from onolys_eval.constants import CODING_TASK as CODING_TASK
from onolys_eval.constants import DETECTION_TASK as DETECTION_TASK
from onolys_eval.constants import RunTask as RunTask

ModelKind = Literal[*MODEL_KINDS]
# Reserved engine value of detection runs: not an evaluation folder, so outside
# `Engine.evaluations()`. A run's task derives from it.
DETECT_ENGINE = "clinician-detect"
HUMAN_LANE = "human"
DETECTION_SCHEMA = "detection.v1"


def task_of_engine(engine: str) -> RunTask:
    """The run kind an engine value belongs to."""
    return DETECTION_TASK if engine == DETECT_ENGINE else CODING_TASK

UPLOADS_COLLECTION = "eval_uploads"
RUNS_COLLECTION = "eval_runs"
SLOTS_COLLECTION = "eval_slots"
SESSIONS_COLLECTION = "eval_sessions"
CELLS_COLLECTION = "eval_cells"
TRANSCRIPT_PREFIX = "eval-transcripts"
GOLD_PREFIX = "gold"
REPORT_PREFIX = "eval-reports"
UPLOADS_PREFIX = "eval-uploads"
ACTIVE_RUN_STATE_VALUES = ("queued", "running")
TERMINAL_CELL_STATE_VALUES = ("done", "failed", "cancelled")
TERMINAL_RUN_STATE_VALUES = (*TERMINAL_CELL_STATE_VALUES, "partial")
RunStatus = Literal[*ACTIVE_RUN_STATE_VALUES, *TERMINAL_RUN_STATE_VALUES, "deleting"]
UnitStatus = Literal[*ACTIVE_RUN_STATE_VALUES, *TERMINAL_CELL_STATE_VALUES]
StoredCellStatus = Literal["pending", "running", *TERMINAL_CELL_STATE_VALUES]
TERMINAL_CELL_STATES = frozenset(TERMINAL_CELL_STATE_VALUES)
TERMINAL_RUN_STATES = frozenset(TERMINAL_RUN_STATE_VALUES)
ACTIVE_RUN_STATES = frozenset(ACTIVE_RUN_STATE_VALUES)
CELL_MAX_ATTEMPTS = 2
CELL_LEASE_S = 900
CELL_TIMEOUT_S = 840
TASK_DEADLINE_S = 900
PREPARATION_MAX_ATTEMPTS = 3
PREPARATION_CONFLICT_TTL_S = 120
SUBMISSION_START_TIMEOUT_MS = 30_000
SUBMISSION_START_HEADER = "x-eval-start-by"
ROUTER_INTERNAL_RETRIES = 1
ROUTER_ALLOWED_FAILS = 5
ROUTER_COOLDOWN_S = 30

TICK_LEASE_S = 120
TICK_DELAY_S = 10
STALE_TICK_S = 60
HANDLER_ERROR_LIMIT = 3
SAMPLES_PER_SPEAKER = 3  # transcript excerpts shown per speaker in the clinician picker
SWEEP_PAGE_SIZE = 50
DELETE_RETRY_DELAY_S = 30
DELETE_MAX_ATTEMPTS = 10
MAX_UNITS = 499
MAX_COMPARE_RUNS = 4
MAX_RUN_ID_CHARS = 64
MAX_COMPARE_ATTEMPTS = MAX_UNITS * 10
MAX_TRANSCRIPT_BYTES = 1024 * 1024
MAX_GOLD_BYTES = 1024 * 1024
# Allow embedded gold plus the audio metadata and JSON framing.
MAX_JSON_BODY_BYTES = MAX_GOLD_BYTES + 65536
# Allow both multipart files plus the session settings and form framing.
MAX_BODY_BYTES = MAX_TRANSCRIPT_BYTES + MAX_GOLD_BYTES + 65536
MAX_UPLOAD_LANGUAGE_CHARS = 64
MAX_DESCRIPTION_CHARS = 4000
MAX_RUN_NAME_CHARS = 200
# Marks runs created by a local dev backend so they stand out in History.
LOCAL_RUN_NAME_PREFIX = "[local]"
SIGNED_URL_TTL_S = 900
DATASET_PREVIEW_TURNS = 12
DATASET_PREVIEW_TURN_CHARS = 500
TRANSCRIBE_DEADLINE_S = 2 * 3600
ZERO_USAGE = {"input_tokens": 0, "output_tokens": 0, "calls": 0}

DOC_ID_PATTERN = r"[A-Za-z0-9_-]+"  # upload, run, cell and unit ids
RUN_ID_PATTERN = r"[A-Za-z0-9][A-Za-z0-9_-]*"
DATASETS_PREFIX = "datasets/"
MANIFEST_FILENAME = "manifest.json"
REPORT_PAGE_SIZE = 50
COMPARE_CACHE_MAX_ENTRIES = 16
COMPARE_CACHE_TTL_S = 10.0
