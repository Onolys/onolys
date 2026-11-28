import type { SessionStatusDoc } from "./api/statusListener";

/** Fixed values with no environment dependence. Per-environment values live in `config.ts`. */

/** Firestore collection holding the PHI-free live status doc of each session. */
export const SESSION_STATUS_COLLECTION = "session_status";

/** Contact address used when `VITE_CONTACT_EMAIL` is unset (the one the landing-page footer already shows). */
export const DEFAULT_CONTACT_EMAIL = "tejitpabari99@gmail.com";

/** App hosts a sign-in email link may return to when it was sent from another environment. */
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
  sampleReportAlias: "/sample-report",
  notFound: "*",
} as const;

export const sessionPath = (id: string) => `/sessions/${id}`;
export const reportPath = (id: string, version: number | string) => `/sessions/${id}/reports/${version}`;
export const interviewPath = (id: string) => `/interviews/${id}`;
/** Matches a report page path (wide layout). */
export const REPORT_PATH_RE = /^\/sessions\/[^/]+\/reports\/[^/]+$/;

/** A session stuck in `transcribing` this long gets a `GET /sessions/{id}`, which makes the API settle it. */
export const STALE_NUDGE_AFTER_MS = 6 * 60_000;
/**
 * The API settles stuck sessions lazily, on a read (api jobs/stale.py). Per state, how long a stuck session
 * waits before that settles it: uploads = signed-URL lifetime (15 min) + 60 s; validating/running =
 * 2 attempts x (480 s deadline + 60 s lease) + 300 s retry slack. `transcribing` has its own, shorter cap.
 */
export const STALE_NUDGE_AFTER_BY_STATE: Partial<Record<SessionStatusDoc["state"], number>> = {
  created: 16 * 60_000,
  uploading: 16 * 60_000,
  transcribing: STALE_NUDGE_AFTER_MS,
  validating: 23 * 60_000,
  running: 23 * 60_000,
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
export const RATING_AUTOSAVE_RETRY_MS = 5000;
export const INTERVIEW_RECONNECT_WINDOW_MS = 60_000;
export const INTERVIEW_RETRY_DELAY_MS = 1000;
export const INTERVIEW_END_WAIT_MS = 3000;
export const QUERY_MAX_RETRIES = 1;
export const QUERY_GC_TIME_MS = 2 * 60 * 1000;
export const QUERY_STALE_TIME_MS = 0;
