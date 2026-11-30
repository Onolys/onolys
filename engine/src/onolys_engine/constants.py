"""Engine constants: file names, folders, shared literals and the default model routes."""

from pathlib import Path

PACKAGE_DIR = Path(__file__).parent
EVALUATIONS_DIR = PACKAGE_DIR / "evaluations"
PROTOCOLS_DIR = PACKAGE_DIR / "protocols"
COMBOS_DIR = PACKAGE_DIR / "combos"
COMBOS_FILE = "combos.yaml"
NO_ADDON = "none"
SEGMENT_KINDS = ("volley", "parts")
CODER_STEPS = ("llm.code_batches", "llm.oneshot")  # plus every `code.*` step
VOLLEY_UNIT = "volley"  # a protocol rule `unit` that merges within one volley
PIPELINE_FILE = "pipeline.yaml"
PROTOCOL_FILE = "protocol.yaml"
DEFINITIONS_DIR = "definitions"
INSTRUCTIONS_DIR = "instructions"
FEWSHOT_DIR = "fewshot"
MITI_EVALUATION = "miti"

JEV_CODE_PROMPT = "prompts/code.md"
JEV_GLOBALS_UNIT = "jev-globals"
JEV_PART_UNIT = "jev-part"
JEV_NO_CODE = "none"

RUN_FAILED_CODE = "run_failed"

# Usage counters summed over metrics records.
USAGE_COUNTERS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")

# Route settings: how the model is asked for JSON, and how prompts are cached.
STRUCTURED_OUTPUT_MODES = ("json_object", "json_schema")
CACHING_MODES = ("none", "provider_implicit", "anthropic_ephemeral")
MODEL_KINDS = ("chat", "classifier")

# Output validation bounds and the feedback sent with a failed answer.
MAX_ISSUES = 20
MAX_ISSUE_LENGTH = 200
MAX_CHANGE_GOAL_CHARS = 4000  # cap on an eval change-goal text; exported, not enforced here
SCHEMA_CONFORMANCE_INSTRUCTION = (
    "Your last answer did not match the schema. Return the complete JSON object; "
    "every required field present, no extra fields, exact enum values"
)

# Engine-defined warning codes; packs may define more (any `[a-z][a-z0-9_]*` string).
RESULT_WARNING_CODES = (
    "short_session",
    "quote_not_found",
    "overlap",
    "insufficient_evidence",
    "capped",
    "coded_window",
    "unknown_speaker",
    "language_not_validated",
    "run_failed",
)

# Report-level warning codes; the engine's result warnings pass through.
REPORT_WARNING_CODES = (
    "reasons_audit_failed",
    "reason_withheld_tone",
    "reasons_audit_partial",
    "tips_failed",
    "fewer_tips",
)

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

# A volley with at least this many clinician words and no located utterance is a coverage gap.
COVERAGE_GAP_WORDS = 40

# Tips.
MIN_TIPS = 3  # fewer valid tips than this triggers one retry
MAX_TIPS_PER_ITEM = 2
MAX_ALTERNATIVE_SENTENCES = 2

# One model spec per run: the name of a route (`cheap|mid|strong`). Steps never name one.
DEFAULT_TIER = "mid"

# Step-level re-asks after a bad reply (code batches over the drop rate, tips): one more call.
BAD_OUTPUT_RETRIES = 1
# The globals step makes the whole call this many times (the client already retries each one
# up to `1 + route.max_retries` attempts); a truncated reply fails at once.
GLOBALS_ROUNDS = 2
# The reflection judge (SR vs CR) makes its call at most this many times, like globals.
REFLECTION_ROUNDS = 2
# Read-only context the reflection judge sees around each reflection (whitespace words).
REFLECTION_CLIENT_TURNS_BEFORE = 2
REFLECTION_WORDS_BEFORE = 150
REFLECTION_WORDS_AFTER = 60

DEFAULT_MAX_OUTPUT_TOKENS = 16000
DEFAULT_CONTEXT_TOKENS = 1_000_000
DEFAULT_TIMEOUT_S = 180
DEFAULT_MAX_CONCURRENCY = 8
DEFAULT_MAX_RETRIES = 3
DEFAULT_BACKOFF_S = 2

_GEMINI = {
    "litellm_id": "gemini/gemini-4-hydrogen",
    "api_key_env": "GEMINI_API_KEY",
    "structured_output_mode": "json_object",
    "caching_mode": "provider_implicit",
    "supports_temperature": False,
    "max_output_tokens": DEFAULT_MAX_OUTPUT_TOKENS,
    "context_tokens": DEFAULT_CONTEXT_TOKENS,
    "timeout_s": DEFAULT_TIMEOUT_S,
    "max_concurrency": DEFAULT_MAX_CONCURRENCY,
    "max_retries": DEFAULT_MAX_RETRIES,
    "backoff_s": DEFAULT_BACKOFF_S,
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
# Free text limits (code points).
TITLE_MAX = 80  # short idea titles (prompt: 3-8 words)
SENTENCE_MAX = 300  # one sentence: rationale, reason, why_it_matters
OBSERVATION_MAX = 400  # "one concise sentence ... 1-2 lines, preserve qualifications"
ALTERNATIVE_MAX = 400  # one or two sentences of replacement wording
QUOTE_MAX = 500  # a quote the model echoes back; stored text always comes from the transcript
MAX_TIPS_PROPOSED = 7  # prompt: "at most 7 tips"
MAX_CITED = 10  # evidence / poor-practice quotes per global

# Fields emitted by the engine; the API enforces the PHI allowlist.
LOG_FIELDS: frozenset[str] = frozenset({
    "request_id", "session_id", "run_id", "step", "status", "outcome",
    "total_ms", "calls", "calls_ok", "input_tokens", "output_tokens",
    "cache_read_tokens", "cache_write_tokens", "models", "retries", "failure", "exc_class",
    "language", "speakers",
    "run_index", "n_runs", "runs_ok", "stage", "stage_status",
    "provider", "model", "http_status", "error_type", "provider_error",
})  # fmt: skip
PROVIDER_ERROR_MAX_CHARS = 300
MAX_FIRST_ISSUES = 10
ROUTES_ENV = "ROUTES_FILE"
DEFAULT_PRESET_ENV = "DEFAULT_PRESET"
DEFAULT_PRESET_NAME = "default"
RESPONSE_FORMAT_ENV = "LLM_RESPONSE_FORMAT"
PROVIDER_ENV = "LLM_PROVIDER"
MODEL_ENV = "LLM_MODEL"
EFFORT_ENV = "LLM_EFFORT"
COMBO_TIMEOUT_S = 300  # per 64000 output tokens
TIMEOUT_TOKENS = 64000
RECORD_ENV = "LLM_RECORD"
LITELLM_LOGGERS = ("litellm", "LiteLLM", "LiteLLM Router", "LiteLLM Proxy")
MAX_CACHE_BREAKPOINTS = 2
RETRY_MARGIN_S = 1.0
# Least time worth starting an attempt under the run deadline.
MIN_ATTEMPT_S = 60.0
EFFORTS = {"none", "low", "medium", "high", "xhigh", "max"}
TRANSIENT_STATUSES = frozenset({408, 429, 500, 502, 503, 504, 529})
TRANSIENT_ERROR_TYPES = frozenset(
    {"APIConnectionError", "APITimeoutError", "Timeout", "ConnectionError", "ReadTimeout",
     "ConnectTimeout", "TimeoutError"}
)  # fmt: skip
QUESTION_BREAK = "question"
QUESTION_TAIL_WORDS = 3  # a short tail after the final question is still a direct question
QUESTION_TAIL_CHARS = 6  # ... for scripts written without spaces
LOCATE_WINDOW_MIN = 0.8
LOCATE_WINDOW_MAX = 1.25
LOCATE_HULL_MAX = 2.5
MODELS_ENV = "MODELS_FILE"
GIT_SHA_ENV = "GIT_SHA"
LITELLM_LOG_ENV = "LITELLM_LOG"
STATUS_STARTED = "started"
STATUS_DONE = "done"
STATUS_FAILED = "failed"
MAX_SHOWN_INPUT_TURNS = 5
ALTERNATIVE_EMPTY_CODE = "alternative_empty"
ALTERNATIVE_SAME_AS_QUOTE_CODE = "alternative_same_as_quote"
ALTERNATIVE_TOO_LONG_CODE = "alternative_too_long"
CAPPED_CODE = "capped"
CONTEXT_QUOTE_CODE = "context_quote"
COVERAGE_GAP_CODE = "coverage_gap"
DUPLICATE_ITEM_TURN_CODE = "duplicate_item_turn"
EMPTY_TEXT_CODE = "empty_text"
FEWER_TIPS_CODE = "fewer_tips"
FIELD_TOO_LONG_CODE = "field_too_long"
INSUFFICIENT_EVIDENCE_CODE = "insufficient_evidence"
INVALID_CODED_SPAN_CODE = "invalid_coded_span"
ITEM_LIMIT_CODE = "item_limit"
LANGUAGE_NOT_VALIDATED_CODE = "language_not_validated"
MISSING_PARAM_CODE = "missing_param"
NOT_CLINICIAN_TURN_CODE = "not_clinician_turn"
OUTPUT_INVALID_CODE = "output_invalid"
OVERLAP_CODE = "overlap"
QUOTE_NOT_FOUND_CODE = "quote_not_found"
REASON_WITHHELD_TONE_CODE = "reason_withheld_tone"
SESSION_TOO_LONG_CODE = "session_too_long"
TEXT_TRUNCATED_CODE = "text_truncated"
TIPS_FAILED_CODE = "tips_failed"
TONE_CODE = "tone"
UNKNOWN_ITEM_CODE = "unknown_item"
UNKNOWN_SPEAKER_CODE = "unknown_speaker"

SHORT_SESSION_CODE = "short_session"
TEXT_CLIP_WORD_BOUNDARY_RATIO = 0.6

# LiteLLM request-echo markers: truncate before request text is logged.
PROVIDER_ECHO_MARKERS = ("Received Messages=", "Invalid Message passed in")

# Abbreviations the sentence splitter's library does not know; a full stop after one ends the
# sentence (e.g. "and so on, etc.").
SENTENCE_END_ABBREVIATIONS = ("etc",)
