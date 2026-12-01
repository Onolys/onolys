"""Shared API configuration and behavior constants."""

import re
from datetime import timedelta
from pathlib import Path
from typing import Literal, get_args

ENV_LOCAL, ENV_TEST, ENV_PROD = "local", "test", "prod"
LOCAL_ENVS = (ENV_LOCAL, ENV_TEST)
ENVS = (*LOCAL_ENVS, "staging", ENV_PROD)
SERVICE_MODES = ("api", "worker", "combined", "voice")
ADAPTER_KINDS = ("stub", "real")
MITI_EVALUATION = "miti"
TEST_PRESET_PREFIX = "test-"  # forced-failure presets: every env except prod
# The web's DEFAULT_APP_HOSTS (onolys/web/src/constants.ts) is the same list;
# tests/test_app_hosts.py keeps them equal. Also in docs/reference/web-email-actions.md.
APP_HOSTS = frozenset({
    "app.onolys.com", "onolys-app.web.app", "onolys-staging-app.web.app",
})


# Provider maps (stt_providers.yaml, voice_providers.yaml) live once in infra/ beside models.yaml,
# one directory above each env's routes file (image: /app/config/). Without ROUTES_FILE (local dev
# and tests run from a checkout) the infra/ files are used.
LOCAL_CONFIG_DIR = Path(__file__).resolve().parents[3] / "infra"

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
RUN_ATTEMPT_BLOB_PREFIX = "{run_prefix}attempts/{attempt}-{candidate}/"
ARTIFACT_BLOB_KEY = "{prefix}{name}.json"
RUN_ARTIFACT_NAMES = ("code", "tips")
LOCAL_BLOB_ROUTE = "/v1/_fake_blob"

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

# Runs and claimed worker steps have the same persisted status values.
TaskStatus = Literal["pending", "running", "done", "failed"]
TASK_PENDING, TASK_RUNNING, TASK_DONE, TASK_FAILED = get_args(TaskStatus)
FailureKind = Literal["transient", "permanent_internal", "user_file"]
FAILURE_TRANSIENT, FAILURE_PERMANENT, FAILURE_USER_FILE = get_args(FailureKind)

ERROR_UPSTREAM_UNAVAILABLE = "upstream_unavailable"
ERROR_DEADLINE_EXCEEDED = "deadline_exceeded"
ERROR_TRANSCRIPTION_FAILED = "transcription_failed"
ERROR_INTERNAL = "internal_error"
RETRYABLE_CODES = (ERROR_UPSTREAM_UNAVAILABLE, ERROR_DEADLINE_EXCEEDED, "rate_limited")
# Mission limits of one coded portion; the engine enforces them (tests pin both sides together).
CODED_MAX_DURATION_S = 25 * 60
CODED_MAX_WORDS = 6000
SESSION_TOO_LONG_MESSAGE = (
    f"The coded portion exceeds {CODED_MAX_DURATION_S // 60} minutes or {CODED_MAX_WORDS} words; "
    "supply a narrower coded_span."
)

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
API_KEY_PREFIX = "onolys"
API_KEY_RE = re.compile(rf"^{API_KEY_PREFIX}_([0-9a-f]{{16}})_([A-Za-z0-9_-]{{43}})$")
# Throttle `last_used_at` writes to the API-key doc.
API_KEY_LAST_USED_EVERY = timedelta(minutes=1)
# Users whose user doc a process already ensured: bound and refresh interval.
SEEN_USERS_MAX = 10_000
SEEN_USERS_TTL_S = 3600
RESEND_EMAIL_URL = "https://api.resend.com/emails"

# Audio upload policy and bounded media processing.
MAX_UPLOAD_BYTES = 300 * 1024 * 1024
MIN_DURATION_S = 1.0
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
AUDIO_CHECK_OK = "ok"
AUDIO_CHECK_MISMATCH = "mismatch"
AUDIO_CHECK_NO_RELAY_DURATION = "skipped_no_relay_duration"
AUDIO_CHECK_NO_INTERVIEW = "skipped_no_interview"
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
TRANSCRIPT_LANGUAGE_RE = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8}){0,3}$")


PRIMARY_TRANSCRIPT_LANGUAGES = frozenset(
    "aa ab ae af ak am an ar as av ay az ba be bg bh bi bm bn bo br bs ca ce ch co cr cs cu cv cy "
    "da de dv dz ee el en eo es et eu fa ff fi fj fo fr fy ga gd gl gn gu gv ha he hi ho hr ht hu "
    "hy hz ia id ie ig ii ik io is it iu ja jv ka kg ki kj kk kl km kn ko kr ks ku kv kw ky la lb "
    "lg li ln lo lt lu lv mg mh mi mk ml mn mr ms mt my na nb nd ne ng nl nn no nr nv ny oc oj om "
    "or os pa pi pl ps pt qu rm rn ro ru rw sa sc sd se sg si sk sl sm sn so sq sr ss st su sv sw "
    "ta te tg th ti tk tl tn to tr ts tt tw ty ug uk ur uz ve vi vo wa wo xh yi yo za zh zu "
    "fil yue".split()
)
STT_MIN_SECOND_SPEAKER_SHARE = 0.10
STT_POLL_INTERVAL_S = 15.0
STT_START_LEASE_S = 120.0  # how long one delivery owns submitting a job to the provider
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

# the one server table of typical stage durations (seconds), shown to users as expected waits;
# rough estimates, not measured. Transcription scales with the recording (see `stage_expected_s`).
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
TaskKind = Literal["validate", "transcribe", "run", "delete", "interview-sweep", "reset-email"]
KINDS: tuple[str, ...] = get_args(TaskKind)
(
    TASK_VALIDATE, TASK_TRANSCRIBE, TASK_RUN, TASK_DELETE, TASK_INTERVIEW_SWEEP, TASK_RESET_EMAIL,
) = KINDS
TaskFailureStage = Literal["validate", "stt", "run"]
TASK_FAILURE_STT = "stt"
DISPATCH_DEADLINE_S = 600

# Recovery limits shared by workers and session sweeps.
MAX_ATTEMPTS = 2  # the Cloud Tasks queue's one automatic retry
TASK_DEADLINE_S = 8 * 60  # handler and evaluation budget, before lease grace
LEASE_GRACE_S = 60
UPLOAD_URL_TTL_S = 900
STALE_MARGIN_S = 60
RETRY_SLACK_S = 300
FAILURES = {
    SESSION_TRANSCRIBING: TASK_TRANSCRIBE, SESSION_VALIDATING: TASK_VALIDATE,
    SESSION_RUNNING: TASK_RUN,
}
RETRY_STEP_STATES = {TASK_VALIDATE: SESSION_VALIDATING, TASK_TRANSCRIBE: SESSION_TRANSCRIBING}
MANUAL_RUN_STATES = (SESSION_AWAITING_INPUT,)
UPLOAD_STATES = (SESSION_CREATED, SESSION_UPLOADING)
BATCH = 25
DELETING_GRACE_S = 600
STALE_STATES = (*UPLOAD_STATES, *FAILURES)

# Session creation limits and request replay.
SESSION_TITLE_MAX_CHARS = 200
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
InterviewState = Literal["created", "live", "ended", "abandoned", "uploaded"]
INTERVIEW_CREATED, INTERVIEW_LIVE, INTERVIEW_ENDED, INTERVIEW_ABANDONED, INTERVIEW_UPLOADED = (
    get_args(InterviewState)
)
INTERVIEW_OPEN_STATES = (INTERVIEW_CREATED, INTERVIEW_LIVE)
INTERVIEW_SWEEP_GRACE_S = 60
SCENARIO_SCHEMA_NAME = "scenario.schema.json"

# Direct transcript upload and speaker selection.
MAX_TRANSCRIPT_BYTES = 1024 * 1024
SAMPLES_PER_SPEAKER = 3
SAMPLE_MAX_CHARS = 300
SPEAKER_CONFIRM_STATES = (SESSION_AWAITING_INPUT,)

# Voice relay handshake and frame limits.
RELAY_SUBPROTOCOL = "onolys-voice"
RELAY_FIREBASE_PROTOCOL_PREFIX = "firebase."
RELAY_AUTH_TIMEOUT_S = 5.0
RELAY_MAX_AUTH_TOKEN_BYTES = 16 * 1024
# consecutive upstream reopens without any content event (audio, turn, handle)
RELAY_MAX_REOPENS = 3
# real-time wait before the 2nd, 3rd... consecutive fruitless reopen
RELAY_REOPEN_BACKOFF_S = 0.25
# live-state poll + checkpoint cadence: bounds free time after an End
RELAY_POLL_INTERVAL_S = 10.0
RELAY_MAX_TEXT_FRAME_BYTES = 4096  # control frames are tiny `{type: ...}` objects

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
