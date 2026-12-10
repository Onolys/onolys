import { generatePath } from "react-router";
import type { SessionStatusDoc } from "./api/statusListener";
import type { Schemas } from "./api/types";

/** Fixed values with no environment dependence. Per-environment values live in `config.ts`. */

/** Browser-local choice for optional Google Analytics. */
export const ANALYTICS_CONSENT_KEY = "onolys-analytics-consent";
export const ANALYTICS_PAGE_SETTLE_MS = 100;

/** Firestore collection holding the PHI-free live status doc of each session. */
export const SESSION_STATUS_COLLECTION = "session_status";
/** Older Firestore status documents use this value until the session settles. */
export const LEGACY_AWAITING_INPUT = "awaiting_input";
export const SESSION_STATUS_STATES = {
  created: true,
  uploading: true,
  validating: true,
  transcribing: true,
  detecting: true,
  running: true,
  report_ready: true,
  failed: true,
  deleting: true,
  upload_incomplete: true,
  cancelled: true,
  upload_failed: true,
} satisfies Record<SessionStatusDoc["state"], true>;

/** Worker step reported on the session status document for clinician detection. */
export const DETECT_CLINICIAN_STEP = "detect-clinician";

/** Display length for an untitled session's change-goal heading. */
export const SESSION_GOAL_HEADING_CHARS = 20;
export const CODED_TRANSCRIPT_HIGHLIGHT_MS = 5_000;

/**
 * App hosts a sign-in email link may return to when it was sent from another environment. The API allow-list
 * (`APP_HOSTS`) must equal this list; the API test suite checks it. A build may narrow it with `VITE_APP_HOSTS`.
 */
export const DEFAULT_APP_HOSTS = ["app.onolys.com", "onolys-app.web.app", "onolys-staging-app.web.app"];

/** Web URL paths, in the router's pattern form. The only place a path string is written. */
export const ROUTES = {
  home: "/",
  new: "/new",
  signup: "/signup",
  login: "/login",
  forgotPassword: "/forgot-password",
  verifyEmail: "/verify-email",
  sessions: "/sessions",
  sessionNew: "/sessions/new",
  session: "/sessions/:id",
  report: "/sessions/:id/reports/:version",
  interviewNew: "/interviews/new",
  interview: "/interviews/:id",
  settings: "/settings",
  authAction: "/auth/action",
  privacy: "/privacy",
  terms: "/terms",
  sample: "/sample",
  notFound: "*",
} as const;

export const /** Fill the session detail route with the ID used by dashboard links and redirects. */ sessionPath = (id: string) => generatePath(ROUTES.session, { id });
export const /** Link to a specific saved report revision, stringifying the version for the route. */ reportPath = (id: string, version: number | string) => generatePath(ROUTES.report, { id, version: String(version) });
export const /** Fill the live interview route after the scenario picker creates an interview. */ interviewPath = (id: string) => generatePath(ROUTES.interview, { id });
/** Matches a report page path (wide layout); built from the `report` route pattern. */
export const REPORT_PATH_RE = new RegExp(`^${ROUTES.report.replace(/:\w+/g, "[^/]+")}$`);

const WORKER_STALE_NUDGE_AFTER_MS = 23 * 60_000;

/** A session stuck in `transcribing` this long gets a `GET /sessions/{id}`, which makes the API settle it. */
export const STALE_NUDGE_AFTER_MS = 6 * 60_000;
/**
 * The API settles stuck sessions lazily, on a read (the api's stuck-session sweep). Per state, how long a stuck session
 * waits before that settles it: uploads = signed-URL lifetime (15 min) + 60 s; validating/detecting/running =
 * 2 attempts x (480 s deadline + 60 s lease) + 300 s retry slack. `transcribing` has its own, shorter cap.
 */
export const STALE_NUDGE_AFTER_BY_STATE: Partial<Record<SessionStatusDoc["state"], number>> = {
  created: 16 * 60_000,
  uploading: 16 * 60_000,
  transcribing: STALE_NUDGE_AFTER_MS,
  validating: WORKER_STALE_NUDGE_AFTER_MS,
  detecting: WORKER_STALE_NUDGE_AFTER_MS,
  running: WORKER_STALE_NUDGE_AFTER_MS,
};
/** While it stays in a stuck state, nudge at most this often. */
export const STALE_NUDGE_EVERY_MS = 60_000;
/** Resubscribe delays after a status-listener drop; when they run out the page shows "Live updates stopped". */
export const RESUBSCRIBE_DELAYS_MS = [1_000, 2_000, 4_000, 8_000, 16_000];
/** While the listener is down, poll the session detail this often. */
export const FALLBACK_POLL_MS = 5_000;
/** Dashboard auto-refresh while any listed session is still moving. */
export const DASHBOARD_POLL_MS = 10_000;

/** Upload pre-check limits stay fresh for one hour. */
export const UPLOAD_LIMITS_STALE_MS = 60 * 60 * 1000;
export const UPLOAD_MAX_AUTO_RETRIES = 2;
/** Wait before automatic upload retry n (0-based): 1 s, 2 s. */
export const UPLOAD_RETRY_BACKOFF_MS = 1000;
export const VOICE_RELAY_SUBPROTOCOL = "onolys-voice";
export const VOICE_RELAY_FIREBASE_PROTOCOL_PREFIX = "firebase.";
export const INTERVIEW_TOKEN_WAIT_MS = 10_000;
export const INTERVIEW_RECONNECT_WINDOW_MS = 60_000;
export const INTERVIEW_RETRY_DELAY_MS = 1000;
export const INTERVIEW_END_WAIT_MS = 3000;
/** A feature the API can switch off per account (the names `GET /v1/me` returns). */
export type FlagName = keyof Schemas["MeFlags"];
/** `/v1/me` stays fresh for one minute. */
export const ME_STALE_TIME_MS = 60_000;
export const QUERY_MAX_RETRIES = 1;
export const QUERY_GC_TIME_MS = 2 * 60 * 1000;
export const QUERY_STALE_TIME_MS = 0;

/** How often a held-back status update is checked for release. */
export const STATUS_QUIET_CHECK_MS = 250;
/** Expected seconds for a timed stage when the server sent no `stage_expected_s`. */
export const DEFAULT_STAGE_EXPECTED_S = 120;
/** Sessions fetched per dashboard page. */
export const SESSIONS_PAGE_SIZE = 20;
/** One audio PUT never gets a deadline under this. */
export const UPLOAD_MIN_TRANSFER_MS = 5 * 60_000;
/** Assumed slow-link speed (128 KiB/s) used to size an upload deadline. */
export const UPLOAD_MIN_BYTES_PER_S = 128 * 1024;
/** Interview audio: microphone capture sample rate. */
export const CAPTURE_RATE = 16000;
/** Interview audio: model playback sample rate. */
export const PLAYBACK_RATE = 24000;
/** 20 ms of audio at the capture rate. */
export const CAPTURE_FRAME_SAMPLES = 320;
