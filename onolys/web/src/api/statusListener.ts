/** Status-subscription seam backed by Firestore in the app. */
import type { FailureKind } from "./errors";
import type { SessionState } from "./types";
import { SESSION_STATUS_STATES } from "../constants";

export interface SessionStatusDoc {
  uid: string;
  /** `upload_failed` is a status-doc-only state (a bad upload leaves no session), so it is not in the OpenAPI enum. */
  state: SessionState | "upload_failed";
  step: string | null;
  progress: number;
  error_code: string | null;
  /** The status doc is a Firestore document, not an OpenAPI schema. */
  error_kind: FailureKind | null;
  retries_left: number | null;
  counted: boolean | null;
  latest_report_version: number | null;
  updated_at: string;
  /** Progress fields: PHI-free numbers and ISO timestamps. */
  /** First entry to `uploading` (a re-run: its start); null before. */
  started_at: string | null;
  /** When the current state was entered. */
  stage_started_at: string | null;
  /** Total ms spent in `awaiting_input`. */
  waited_ms: number;
  /** Recording duration in seconds, set once validated. */
  audio_s: number | null;
  /** Base % of the next stage (99 on the last stage); null when there is none. */
  progress_next: number | null;
  /** Typical seconds the current stage takes; null when untimed. */
  stage_expected_s: number | null;
  transcript_ready: boolean;
  speaker_confirmed: boolean;
  rating_submitted: boolean;
}

const /** Keep parseable timestamp strings or convert Firestore timestamps to ISO, leaving invalid values unset. */ isoOrNull = (v: unknown): string | null => {
  if (typeof v === "string") return Number.isFinite(Date.parse(v)) ? v : null;
  if (v && typeof (v as { toDate?: unknown }).toDate === "function") {
    const date = (v as { toDate(): Date }).toDate();
    return Number.isFinite(date.getTime()) ? date.toISOString() : null;
  }
  return null;
};
const /** Accept finite status values so missing or invalid values can use downstream defaults. */ numOrNull = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);

/**
 * The one place a raw status doc (Firestore data with Timestamps, or the REST detail reshaped to the same keys)
 * becomes a `SessionStatusDoc`. Both the live listener and the REST fallback go through it so they cannot drift:
 * add a field to `SessionStatusDoc` here and both paths carry it.
 */
export function normalizeStatusDoc(d: Record<string, unknown>): SessionStatusDoc {
  const { state } = d;
  const progress = numOrNull(d.progress);
  const updatedAt = isoOrNull(d.updated_at);
  if (typeof state !== "string" || !Object.hasOwn(SESSION_STATUS_STATES, state)
      || progress === null || progress < 0 || progress > 100 || updatedAt === null) {
    throw new Error("Invalid session status document.");
  }
  return {
    uid: String(d.uid ?? ""),
    state: state as SessionStatusDoc["state"],
    step: typeof d.step === "string" ? d.step : null,
    progress,
    error_code: typeof d.error_code === "string" ? d.error_code : null,
    error_kind: typeof d.error_kind === "string" ? (d.error_kind as FailureKind) : null,
    retries_left: numOrNull(d.retries_left),
    counted: typeof d.counted === "boolean" ? d.counted : null,
    latest_report_version: numOrNull(d.latest_report_version),
    updated_at: updatedAt,
    started_at: isoOrNull(d.started_at),
    stage_started_at: isoOrNull(d.stage_started_at),
    waited_ms: numOrNull(d.waited_ms) ?? 0,
    audio_s: numOrNull(d.audio_s),
    progress_next: numOrNull(d.progress_next),
    stage_expected_s: numOrNull(d.stage_expected_s),
    transcript_ready: d.transcript_ready === true,
    speaker_confirmed: d.speaker_confirmed === true,
    rating_submitted: d.rating_submitted === true,
  };
}

export type Unsubscribe = () => void;

export interface StatusListener {
  /**
   * `onStatus(null)` = the doc does not exist (deleted). `onError` = listener
   * failure or permission-denied; the caller polls `GET /sessions/{id}` and resubscribes with backoff.
   */
  subscribe(
    sessionId: string,
    onStatus: (doc: SessionStatusDoc | null) => void,
    onError: (err: Error) => void,
  ): Unsubscribe;
}

let active: StatusListener | null = null;

/** Register the app-wide source of live session snapshots, or clear it for teardown. */
export function setStatusListener(listener: StatusListener | null): void {
  active = listener;
}

/** Read the configured source of live snapshots and fail if app setup has yet to register it. */
export function getStatusListener(): StatusListener {
  if (!active) throw new Error("No status listener registered (set one at app start).");
  return active;
}
