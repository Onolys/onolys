"""Engine constants: file names, folders, shared literals and the default model routes."""

from pathlib import Path

PACKAGE_DIR = Path(__file__).parent
EVALUATIONS_DIR = PACKAGE_DIR / "evaluations"
PROTOCOLS_DIR = PACKAGE_DIR / "protocols"
PIPELINE_FILE = "pipeline.yaml"
PROTOCOL_FILE = "protocol.yaml"
DEFINITIONS_DIR = "definitions"
MITI_EVALUATION = "miti"

RUN_FAILED_CODE = "run_failed"

# Roles a pipeline step knows: the subject is the person being evaluated, `other` everyone else.
ROLE_SUBJECT = "subject"
ROLE_OTHER = "other"

# Progress stages.
STAGE_CODE = "code"
STAGE_TIPS = "tips"
STAGE_ASSEMBLE = "assemble"

MS_PER_MINUTE = 60_000
SCHEMA_VERSION = "0.0.1"  # result and report schema version
HASH_LENGTH = 16  # hex characters kept of a content hash
UNCODED = "uncoded"  # `uncounted_reason` of an utterance the model gave no code

# `locate` (quote -> offsets) fuzzy-match knobs.
LOCATE_FUZZY_THRESHOLD = 90
LOCATE_FUZZY_MIN_LEN = 12

# Context shown with each volley.
CLIENT_CONTEXT_TURNS = 4
CLIENT_CONTEXT_WORDS = 150
CLIENT_CONTEXT_CHARS = 300  # for scripts written without spaces
PREVIOUS_VOLLEY_WORDS = 100

# A volley with at least this many clinician words and no located utterance is a coverage gap.
COVERAGE_GAP_WORDS = 40

# Tips.
MIN_TIPS = 3  # fewer valid tips than this triggers one retry
MAX_TIPS_PER_ITEM = 2
MAX_ALTERNATIVE_SENTENCES = 2

# One model spec per run: the name of a route (`cheap|mid|strong`). Steps never name one.
DEFAULT_TIER = "mid"

# Output-schema retry: a reply that is not valid JSON for the schema is asked for once more.
BAD_OUTPUT_RETRIES = 1

_GEMINI = {
    "litellm_id": "gemini/gemini-4-hydrogen",
    "api_key_env": "GEMINI_API_KEY",
    "structured_output_mode": "json_object",
    "caching_mode": "provider_implicit",
    "supports_temperature": False,
    "max_output_tokens": 16000,
    "context_tokens": 1_000_000,
    "timeout_s": 180,
    "max_concurrency": 8,
    "max_retries": 3,
    "backoff_s": 2,
    "extra_params": {"reasoning_effort": "low"},
}
_CLAUDE = {
    **_GEMINI,
    "litellm_id": "anthropic/claude-sonnet-5-5",
    "api_key_env": "ANTHROPIC_API_KEY",
    "caching_mode": "anthropic_ephemeral",
    "extra_params": {},
}
# Default routes, used when env ROUTES_FILE is unset; a routes file overrides only what differs.
# Every default route runs on the Gemini API; the `claude` preset flips them to Claude Sonnet.
DEFAULT_ROUTES: dict[str, dict] = {
    "cheap": dict(_GEMINI),
    "mid": {**_GEMINI, "litellm_id": "gemini/gemini-4-neon"},
    "strong": {**_GEMINI, "litellm_id": "gemini/gemini-4-neon"},
}
DEFAULT_PRESETS: dict[str, dict] = {
    "default": {"routes": {}},
    "claude": {"routes": {name: dict(_CLAUDE) for name in ("cheap", "mid", "strong")}},
}
