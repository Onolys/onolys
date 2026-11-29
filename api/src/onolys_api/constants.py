"""Shared API configuration and behavior constants."""

from datetime import timedelta
from pathlib import Path
from typing import Literal, get_args

ENVS = ("local", "test", "staging", "prod")
SERVICE_MODES = ("api", "worker", "combined", "voice")
ADAPTER_KINDS = ("stub", "real")
MITI_EVALUATION = "miti"
LOCAL_ENVS = ("local", "test")
# Keep in sync with the web action handler and docs/reference/web-email-actions.md.
APP_HOSTS = frozenset({
    "app.onolys.com", "onolys-app.web.app", "onolys-staging-app.web.app",
})


# Provider maps (stt_providers.yaml, voice_providers.yaml) live next to the env's routes file
# (infra/<env>/); the image copies them to config/<env>/. Without ROUTES_FILE (local dev and tests
# run from a checkout) the staging files are used.
LOCAL_CONFIG_DIR = Path(__file__).resolve().parents[3] / "infra" / "staging"

# User-visible retries of a transient failure; not environment-configurable.
MAX_SESSION_RETRIES = 3

# Native Firestore commit attempts before retrying an aborted transaction.
FIRESTORE_TRANSACTION_ATTEMPTS = 5
FIRESTORE_PAGE_LIMIT = 50

# Persisted Firestore names and document ids.
USERS_COLLECTION = "users"
SESSIONS_COLLECTION = "sessions"
SESSION_STATUS_COLLECTION = "session_status"
RECORDINGS_COLLECTION = "recordings"
TRANSCRIPTS_COLLECTION = "transcripts"
RATINGS_COLLECTION = "ratings"
RUNS_COLLECTION = "runs"
REPORTS_COLLECTION = "reports"
API_KEYS_COLLECTION = "api_keys"
USAGE_COLLECTION = "usage"
INTERVIEWS_COLLECTION = "interviews"
IDEMPOTENCY_COLLECTION = "idempotency"
MAINTENANCE_COLLECTION = "_maintenance"
ACTIVE_SCAN_ID = "sweep_active_runs"
RATING_DRAFT_ID = "draft"
TRANSCRIPT_ID = "current"

# Existing object addresses; keep upload staging separate from committed session data.
SESSION_BLOB_PREFIX = "{uid}/{sid}/"
UPLOAD_BLOB_PREFIX = "uploads/{uid}/{sid}/"
AUDIO_BLOB_PREFIX = "{uid}/{sid}/audio/"
STAGING_BLOB_KEY = "uploads/{uid}/{sid}/{upload_id}"
ORIGINAL_BLOB_KEY = "{uid}/{sid}/audio/original.{fmt}"
CANONICAL_BLOB_KEY = "{uid}/{sid}/audio/canonical.flac"
TRANSCRIPT_BLOB_KEY = "{uid}/{sid}/transcript.json"
TRANSCRIPT_UPLOAD_BLOB_KEY = "{uid}/{sid}/transcripts/{transcript_id}.json"
REPORT_BLOB_KEY = "{uid}/{sid}/reports/{report_id}.json"
MAX_INLINE_BYTES = 500 * 1024

RUN_BLOB_PREFIX = "{uid}/{sid}/runs/{run_id}/"
ARTIFACT_BLOB_KEY = "{uid}/{sid}/runs/{run_id}/{name}.json"

# Session state names and their Pydantic Literal aliases.
SessionState = Literal[
    "created",
    "uploading",
    "validating",
    "transcribing",
    "awaiting_input",
    "running",
    "report_ready",
    "failed",
    "deleting",
    "upload_incomplete",
    "cancelled",
]
# Only the status doc has this state: a discarded upload has no session document.
StatusState = Literal[SessionState, "upload_failed"]
STATES: tuple[str, ...] = get_args(SessionState)
(
    SESSION_CREATED,
    SESSION_UPLOADING,
    SESSION_VALIDATING,
    SESSION_TRANSCRIBING,
    SESSION_AWAITING_INPUT,
    SESSION_RUNNING,
    SESSION_REPORT_READY,
    SESSION_FAILED,
    SESSION_DELETING,
    SESSION_UPLOAD_INCOMPLETE,
    SESSION_CANCELLED,
) = STATES

# Usage quotas and their refusal states.

# Kind -> usage-doc counter field. `runs` is the stored eval count.
KIND_FIELD = {"eval": "runs", "interview": "interviews"}
_CANCEL_EARLY = frozenset({
    SESSION_CREATED, SESSION_UPLOADING, SESSION_UPLOAD_INCOMPLETE, SESSION_VALIDATING,
})
CANCELLABLE_STATES = _CANCEL_EARLY | {SESSION_TRANSCRIBING, SESSION_AWAITING_INPUT, SESSION_RUNNING}
# Run-start refusals and the session error code held first runs expose.
START_OUTCOME = {"day_cap": "daily_cap", "concurrent": "concurrent"}
HELD_ERROR_CODE = {
    "daily_cap": "daily_cap_reached",
    "concurrent": "concurrent_runs",
}
DAILY_MESSAGE = "Daily run limit reached."
CONCURRENT_MESSAGE = "Too many runs in progress."
INTERVIEW_DAILY_MESSAGE = "Daily AI interview limit reached."

AUTH_CLOCK_SKEW_S = 10
# Throttle `last_used_at` writes to the API-key doc.
API_KEY_LAST_USED_EVERY = timedelta(minutes=1)
# Users whose user doc a process already ensured: bound and refresh interval.
SEEN_USERS_MAX = 10_000
SEEN_USERS_TTL_S = 3600

# Audio upload policy and bounded media processing.
MAX_UPLOAD_BYTES = 300 * 1024 * 1024
MIN_DURATION_S = 1.0
DEFAULT_MAX_DURATION_S = 20 * 60.0  # fallback; the real limit is `max_audio_s` on the STT provider
SHORT_RECORDING_S = 10 * 60.0
# when the container carries no duration (browser WebM), cap the transcode this far past the limit
UNKNOWN_DURATION_MARGIN_S = 30.0
FLAC_RATE_HZ = 16_000
CANONICAL_MIME = "audio/flac"
PROBE_TIMEOUT_S = 60
TRANSCODE_TIMEOUT_S = 300

# format -> canonical content type (what `required_headers` pins)
CANONICAL_TYPES: dict[str, str] = {
    "mp3": "audio/mpeg",
    "wav": "audio/wav",
    "m4a": "audio/mp4",
    "webm": "audio/webm",
    "ogg": "audio/ogg",
}
# The one accepted-types table: format key -> (accepted MIME types, accepted extensions).
# `sniff` returns only these keys; `resolve_format` and `GET /v1/upload-limits` derive from it.
ACCEPTED_FORMATS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "mp3": (("audio/mpeg", "audio/mp3", "audio/x-mp3", "audio/mpeg3"), ("mp3",)),
    "wav": (("audio/wav", "audio/x-wav", "audio/wave", "audio/vnd.wave"), ("wav", "wave")),
    "m4a": (("audio/mp4", "audio/x-m4a", "audio/m4a"), ("m4a", "mp4")),
    "webm": (("audio/webm",), ("webm",)),
    "ogg": (("audio/ogg", "application/ogg"), ("ogg", "oga")),
}

AUDIO_CPU_LIMIT_S = 600
AUDIO_ADDRESS_SPACE_BYTES = 4 * 1024**3
AUDIO_OUTPUT_FILE_BYTES = 2 * 1024**3
AUDIO_OPEN_FILES = 256
AUDIO_SNIFF_BYTES = 64
AUDIO_HASH_CHUNK_BYTES = 1024 * 1024
SHORT_WARNING = "short_recording"
SHORT_INTERVIEW_WARNING = "short_interview"
AUDIO_CHECK_EVENT = "interview_audio_check"
AUDIO_CHECK_RESULTS = ("ok", "mismatch", "skipped_no_relay_duration", "skipped_no_interview")
AUDIO_DEMUXERS = {"wav": "wav", "mp3": "mp3", "ogg": "ogg", "m4a": "mov", "webm": "matroska,webm"}

# Transcription providers and transcript upload constraints.
STT_MAX_GAP_MS = 2000
STT_FIXTURE_VERSION = "fixture-1"
STUB_FAIL_CODE = "[fail:code]"
STUB_FAIL_TIPS = "[fail:tips]"
STUB_FAIL_NO_SPEECH = "[fail:no_speech]"
STUB_FAIL_SPEAKERS = "[fail:speakers_not_separated]"
STUB_FAIL_TRANSCRIPTION = "[fail:transcription_failed]"
STUB_HINT_KEY = "stub_hint"
TRANSCRIPT_MAX_TURNS = 5_000
TRANSCRIPT_MAX_TURN_CHARS = 20_000
TRANSCRIPT_MAX_SPEAKERS = 8
TRANSCRIPT_MIN_WORDS = 50
STT_MIN_SECOND_SPEAKER_SHARE = 0.10
STT_POLL_INTERVAL_S = 15.0
STT_START_LEASE_S = 120.0  # how long one delivery owns submitting a job to the provider
STT_TIME_LIMIT_S = 20 * 60.0
STT_FILE_NAME = "stt_providers.yaml"

# Session transitions, status fields and processing progress.
_NOT_DELETING = (
    SESSION_CREATED,
    SESSION_UPLOADING,
    SESSION_VALIDATING,
    SESSION_TRANSCRIBING,
    SESSION_AWAITING_INPUT,
    SESSION_RUNNING,
    SESSION_REPORT_READY,
    SESSION_FAILED,
    SESSION_UPLOAD_INCOMPLETE,
    SESSION_CANCELLED,
)

TRANSITIONS: dict[str, frozenset[str]] = {
    SESSION_CREATED: frozenset(
        {
            SESSION_AWAITING_INPUT,
            SESSION_UPLOADING,
            SESSION_UPLOAD_INCOMPLETE,
            SESSION_DELETING,
            SESSION_CANCELLED,
        }
    ),
    # uploading -> uploading: a fresh signed URL for the same session
    SESSION_UPLOADING: frozenset(
        {
            SESSION_UPLOADING,
            SESSION_UPLOAD_INCOMPLETE,
            SESSION_VALIDATING,
            SESSION_DELETING,
            SESSION_CANCELLED,
        }
    ),
    # never uploaded (lazy stale check): a fresh URL resumes it; a late PUT still completes
    SESSION_UPLOAD_INCOMPLETE: frozenset(
        {SESSION_UPLOADING, SESSION_VALIDATING, SESSION_DELETING, SESSION_CANCELLED}
    ),
    SESSION_VALIDATING: frozenset(
        {SESSION_TRANSCRIBING, SESSION_FAILED, SESSION_DELETING, SESSION_CANCELLED}
    ),
    SESSION_TRANSCRIBING: frozenset(
        {SESSION_AWAITING_INPUT, SESSION_FAILED, SESSION_DELETING, SESSION_CANCELLED}
    ),
    SESSION_AWAITING_INPUT: frozenset({SESSION_RUNNING, SESSION_DELETING, SESSION_CANCELLED}),
    SESSION_RUNNING: frozenset(
        {SESSION_REPORT_READY, SESSION_FAILED, SESSION_DELETING, SESSION_CANCELLED}
    ),
    SESSION_REPORT_READY: frozenset({SESSION_RUNNING, SESSION_DELETING}),  # re-run
    # one retry path: re-enter the step that failed (`POST /sessions/{id}/retry`)
    SESSION_FAILED: frozenset(
        {SESSION_RUNNING, SESSION_VALIDATING, SESSION_TRANSCRIBING, SESSION_DELETING}
    ),
    SESSION_CANCELLED: frozenset({SESSION_DELETING}),  # terminal: only Delete leaves it
    SESSION_DELETING: frozenset(),
}
assert set(TRANSITIONS) == set(STATES) and all(
    SESSION_DELETING in TRANSITIONS[s] for s in _NOT_DELETING
)

FLAGS = ("transcript_ready", "speaker_confirmed", "rating_submitted", "has_rating")

# fields of session_status/{sid} (everything the web may read; no text)
STATUS_FIELDS = frozenset(
    {
        "uid",
        "state",
        "step",
        "progress",
        "error_code",
        "error_kind",
        "retries_left",
        "counted",
        "latest_report_version",
        "updated_at",
        "expire_at",
        "started_at",
        "stage_started_at",
        "waited_ms",
        "audio_s",
        "progress_next",
        "stage_expected_s",
        *FLAGS,
    }
)


# progress table
STATE_PROGRESS: dict[str, int] = {
    SESSION_CREATED: 0,
    SESSION_UPLOADING: 5,
    SESSION_VALIDATING: 10,
    SESSION_TRANSCRIBING: 20,
    SESSION_AWAITING_INPUT: 40,
    SESSION_RUNNING: 45,
    SESSION_REPORT_READY: 100,
}
RUN_START_PROGRESS = STATE_PROGRESS[SESSION_RUNNING]
STAGE_WEIGHTS: dict[str, int] = {"code": 40, "tips": 8, "assemble": 3}
STAGES = tuple(STAGE_WEIGHTS)  # 45 + 51 = 96: under the 99 cap
MAX_PROGRESS = 99  # 100 belongs to `report_ready`

# the state a state hands over to (its bar segment ends at that state's base)
NEXT_STATE = {
    SESSION_CREATED: SESSION_UPLOADING,
    SESSION_UPLOADING: SESSION_VALIDATING,
    SESSION_VALIDATING: SESSION_TRANSCRIBING,
    SESSION_TRANSCRIBING: SESSION_AWAITING_INPUT,
    SESSION_AWAITING_INPUT: SESSION_RUNNING,
}

# the one server table of typical stage durations (seconds). Placeholders, except
# transcription, which scales with the recording (see `stage_expected_s`).
STAGE_EXPECTED_S: dict[str, int] = {
    SESSION_UPLOADING: 30,
    SESSION_VALIDATING: 15,
    "code": 120,
    "tips": 40,
    "assemble": 15,
}
TRANSCRIBE_BASE_S, TRANSCRIBE_PER_AUDIO_S = 20, 0.2
TRANSCRIBE_MIN_S, TRANSCRIBE_MAX_S = 30, 600


# Task delivery kinds and the Cloud Tasks HTTP deadline.
TaskKind = Literal[
    "validate", "transcribe", "transcribe-poll", "run", "delete", "interview-sweep", "reset-email"
]
KINDS: tuple[str, ...] = get_args(TaskKind)
DISPATCH_DEADLINE_S = 600

# Recovery limits shared by workers and session sweeps.
MAX_ATTEMPTS = 2  # the Cloud Tasks queue's one automatic retry
DEADLINE_S = 8 * 60
RUN_DEADLINE_S = 8 * 60  # whole evaluation; a shorter task context deadline wins
LEASE_GRACE_S = 60
UPLOAD_URL_TTL_S = 900
STALE_MARGIN_S = 60
RETRY_SLACK_S = 300
STEP = "transcribe"
LOST_TASK_CODE = "deadline_exceeded"
FAILURES = {SESSION_TRANSCRIBING: STEP, SESSION_VALIDATING: "validate", SESSION_RUNNING: "run"}
UPLOAD_STATES = (SESSION_CREATED, SESSION_UPLOADING)
UPLOAD_INCOMPLETE = SESSION_UPLOAD_INCOMPLETE
BATCH = 25
DELETING_GRACE_S = 600
STALE_STATES = (*UPLOAD_STATES, *FAILURES)

# Session creation replay retention and header validation.
IDEMPOTENCY_TTL = timedelta(hours=24)
MAX_KEY_LEN = 200


# Rating-card JSON size, schema version and protocol-independent field limits.
RATING_SCHEMA_VERSION = "miti-1"
MAX_CARD_BYTES = 256 * 1024
RATING_MAX_TEXT = 1000  # reason / note / example text
RATING_MAX_NOTES = 3000
RATING_MAX_ISSUE_SEGMENT = 64  # bound echoed unknown keys; never card text
RATING_MAX_ISSUES = 20

# Voice provider configuration resources.
VOICE_FILE_NAME = "voice_providers.yaml"

# Practice interview settlement and delayed sweep margin.
INTERVIEW_CREATED, INTERVIEW_LIVE, INTERVIEW_ABANDONED = "created", "live", "abandoned"
INTERVIEW_OPEN_STATES = (INTERVIEW_CREATED, INTERVIEW_LIVE)
INTERVIEW_SWEEP_GRACE_S = 60
SCENARIO_SCHEMA_NAME = "scenario.schema.json"
SCENARIO_PUBLIC_FIELDS = ("id", "title", "difficulty", "summary", "language", "voice")

# Direct transcript upload and speaker selection.
MAX_TRANSCRIPT_BYTES = 1024 * 1024
SAMPLES_PER_SPEAKER = 3
SAMPLE_MAX_CHARS = 300
SPEAKER_CONFIRM_STATES = (SESSION_AWAITING_INPUT,)

# Voice relay: waits, reconnect limits and frame caps.
RELAY_AUTH_TIMEOUT_S = 10.0
# consecutive upstream reopens without any content event (audio, turn, handle)
RELAY_MAX_REOPENS = 3
# real-time wait before the 2nd, 3rd... consecutive fruitless reopen
RELAY_REOPEN_BACKOFF_S = 0.25
# live-state poll + checkpoint cadence: bounds free time after an End
RELAY_POLL_INTERVAL_S = 10.0
RELAY_MAX_TEXT_FRAME_BYTES = 4096  # control frames are tiny `{type: ...}` objects
# the first frame, read before auth: a Firebase ID token + JSON
RELAY_MAX_AUTH_FRAME_BYTES = 16 * 1024

# Structured log field caps.
MAX_MESSAGE_CHARS = 300
MAX_VALUE_CHARS = 200
FIELD_CAPS: dict[str, int] = {"provider_error": 300}

# How long a discarded upload's status doc stays, and caps on client-reported fields.
UPLOAD_FAILED_TTL = timedelta(days=7)
CLIENT_CAPS = {"web_version": 64, "user_agent": 200, "recorder_mime": 100, "audio_engine": 100}

# Signed read-URL lifetime.
READ_URL_TTL_S = 5 * 60

# Far past any real report count; keeps the version query clear of int64 overflow.
MAX_REPORT_VERSION = 1_000_000

# Uploads use signed URLs; the largest JSON body is a 256 KiB rating card.
MAX_JSON_BODY_BYTES = 1024 * 1024

# Default Vertex location for the live voice provider.
VOICE_DEFAULT_LOCATION = "us-central1"

# Google Chirp adapter identity, default location and the global endpoint.
CHIRP_ADAPTER_VERSION = "google-chirp3-1"
STT_DEFAULT_LOCATION = "us"
STT_GLOBAL_ENDPOINT = "speech.googleapis.com"

# Public error body schema version.
ERROR_SCHEMA_VERSION = "0.0.1"
