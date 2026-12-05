/**
 * Error codes (the API public error response, plus the web error table)
 * mapped to plain, fixed messages. Messages never include server text or
 * instance values (no PHI in error messages).
 */
import type { components } from "./schema";
import type { SessionStatusDoc } from "./statusListener";
import type { UploadLimits } from "./types";
import { formatMinutes, formatUploadSize, formatUploadTypes } from "./uploadLimits";

export const GENERIC_MESSAGE = "Something went wrong. Please try again.";

const MESSAGES = {
  transcript_invalid: "We couldn't read this transcript. Check its format and upload it again.",
  transcript_too_large: "This transcript is larger than the upload limit. Upload a smaller file.",
  empty_transcript: "The transcript needs more dialogue. Upload a longer transcript.",
  session_too_long:
    "This session is too long to code. Upload a shorter recording or transcript, or set a narrower coded span on New session.",
  invalid_coded_span: "The coded range is invalid. Check the range and try again.",
  unsupported_audio:
    "We can't use this file type. Choose a supported recording format.",
  audio_too_long: "This recording is too long to upload. Upload a shorter recording.",
  audio_too_large:
    "This recording is larger than the upload limit. Upload a smaller file.",
  audio_unreadable: "We couldn't read this audio file. Try exporting it again.",
  upload_network: "The connection dropped during the upload. Check your connection and try again.",
  upload_timeout: "The upload timed out. Try uploading again.",
  upload_target_expired: "The upload link expired. Retry the upload to get a new link.",
  upload_unavailable: "The upload service is busy right now. Try again in a minute.",
  upload_rejected: "The upload service rejected this recording. Try uploading again.",
  no_speech: "We couldn't hear enough speech in this recording",
  speakers_not_separated: "We couldn't tell the two speakers apart in this recording",
  transcription_failed: "Transcription didn't finish",
  rating_invalid: "Some of your rating needs a change. Check the highlighted fields.",
  upstream_unavailable: "A service we depend on is busy right now. Please try again in a minute.",
  monthly_cap_reached: "You've reached this month's limit.",
  interview_cap_reached: "You've reached this month's AI interview limit.",
  email_unverified: "Verify your email address to continue. Open Verify email from the menu.",
  invalid_state: "That isn't possible at this stage of the session. Refresh and try again.",
  rate_limited: "You're going a little fast. Wait a moment and try again.",
  unauthenticated: "Your sign-in has expired. Please sign in again.",
  forbidden: "You don't have access to do that.",
  feature_disabled: "This feature isn't available for your account right now.",
  not_found: "We couldn't find that. It may have been deleted.",
  interview_too_long:
    "This interview recording is longer than allowed. Start a new practice interview.",
  rating_final: "Your rating is final. It can't be changed or run again.",
  conflict: "That request clashes with an earlier one. Refresh and try again.",
  internal_error: GENERIC_MESSAGE,
  // Server-side failure codes: internal copy, no detail for the user.
  output_invalid: GENERIC_MESSAGE,
  deadline_exceeded: GENERIC_MESSAGE,
  run_failed: GENERIC_MESSAGE,
  provider_credits_exhausted: GENERIC_MESSAGE,
  clinician_detection_failed: "We could not tell who spoke as the clinician. Upload again.",
} as const satisfies Record<string, string>;

export type ErrorCode = keyof typeof MESSAGES;

/** Check that a server code has an entry in the local message catalog. */
function isKnown(code: string | undefined): code is ErrorCode {
  return code !== undefined && Object.hasOwn(MESSAGES, code);
}

const LIMIT_MESSAGES = {
  transcript_too_large: (limits: UploadLimits) =>
    `This transcript is over ${formatUploadSize(limits.transcript_max_bytes)}. Upload a smaller file.`,
  empty_transcript: (limits: UploadLimits) =>
    `The transcript needs at least ${limits.transcript_min_words.toLocaleString("en-US")} words. Upload a longer transcript.`,
  unsupported_audio: (limits: UploadLimits) =>
    `We can't use this file type. Choose a recording in ${formatUploadTypes(limits.extensions)} format.`,
  audio_too_large: (limits: UploadLimits) =>
    `This file is over ${formatUploadSize(limits.max_bytes)}. Upload a smaller file.`,
  session_too_long: (limits: UploadLimits) =>
    `The coded part is over ${formatMinutes(limits.coded_max_duration_s)} minutes or ${limits.coded_max_words.toLocaleString("en-US")} words. Upload a shorter recording or transcript, or set a narrower coded span on New session.`,
  interview_too_long: (limits: UploadLimits) =>
    `This interview recording is longer than ${formatMinutes(limits.interview_max_duration_s)} minutes. Start a new practice interview.`,
} satisfies Partial<Record<ErrorCode, (limits: UploadLimits) => string>>;

/** Recognize codes whose message can include the current upload limits. */
export function isUploadLimitError(code: string | null | undefined): code is keyof typeof LIMIT_MESSAGES {
  return typeof code === "string" && Object.hasOwn(LIMIT_MESSAGES, code);
}

export interface MessageContext {
  /** Reset date for the monthly cap codes, already formatted. */
  resetsAt?: string;
  limits?: UploadLimits;
  /** Exact duration used for the current check. Other sessions can use another STT provider. */
  audioDurationLimit?: number;
}

/** Choose local copy for the server code, using quota reset times or upload limits when available. */
export function messageForCode(code: string | undefined, ctx: MessageContext = {}): string {
  if (!isKnown(code)) return GENERIC_MESSAGE;
  if (code === "monthly_cap_reached" && ctx.resetsAt) {
    return `You've reached this month's limit. It resets on ${ctx.resetsAt}.`;
  }
  if (code === "interview_cap_reached" && ctx.resetsAt) {
    return `You've reached this month's AI interview limit. It resets on ${ctx.resetsAt}.`;
  }
  const { limits, audioDurationLimit } = ctx;
  if (code === "audio_too_long" && audioDurationLimit !== undefined) {
    return `Recordings can be up to ${formatMinutes(audioDurationLimit)} minutes long. Upload a shorter recording.`;
  }
  if (limits && isUploadLimitError(code)) return LIMIT_MESSAGES[code](limits);
  return MESSAGES[code];
}

/** Cancel copy: a 409 means the session already ended; anything else is a retryable failure. */
export const CANCEL_CONFLICT_MESSAGE = "This session already finished or failed.";
export const CANCEL_FAILED_MESSAGE = "We couldn't cancel this session. Try again.";

/** Explain a cancellation conflict separately from other failures to cancel a run. */
export function cancelErrorMessage(err: unknown): string {
  return err instanceof ApiError && err.status === 409 ? CANCEL_CONFLICT_MESSAGE : CANCEL_FAILED_MESSAGE;
}

/** Failure kinds the server persists on the status doc. */
export type FailureKind = "transient" | "permanent_internal" | "user_file";

/** The status-doc fields `failureView` reads, derived from `SessionStatusDoc`. */
export type FailureDoc = Partial<Pick<SessionStatusDoc, "error_code" | "error_kind" | "retries_left" | "counted">>;

export type FailureAction = "retry" | "new_session" | "upload_different";

export interface FailureView {
  action: FailureAction;
  message: string;
  /** A second sentence shown under the message, when the policy needs one. */
  note?: string;
}

const NOT_COUNTED = "This did not count toward your limit.";
const INTERNAL_MESSAGE = `Something went wrong on our side. ${NOT_COUNTED} Please start a new session.`;

/**
 * What a failed session's card says and offers, driven by the server's `error_kind`
 * (no code lists here). No kind, or an unknown kind, reads as a permanent internal failure.
 */
export function failureView(doc: FailureDoc, ctx: MessageContext = {}): FailureView {
  const code = doc.error_code ?? undefined;
  switch (doc.error_kind) {
    case "transient":
      if ((doc.retries_left ?? 0) > 0) {
        return { action: "retry", message: messageForCode(code, ctx), note: NOT_COUNTED };
      }
      return {
        action: "new_session",
        message: "We couldn't finish this after several tries. Start a new session.",
      };
    case "user_file":
      return {
        action: "upload_different",
        message: messageForCode(code, ctx),
        note: doc.counted === true ? "This counted toward your limit." : undefined,
      };
    default:
      return { action: "new_session", message: INTERNAL_MESSAGE };
  }
}

type ErrorDetail = components["schemas"]["ErrorDetailModel"];

/** Carry the HTTP status, public error code, and request reference for reporting an API failure. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: ErrorDetail[];
  readonly requestId?: string;

  constructor(status: number, code: string, details: ErrorDetail[], requestId?: string) {
    super(`API error ${status} ${code}`);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.requestId = requestId;
  }

  get userMessage(): string {
    return messageForCode(this.code);
  }
}

/** Guard object-shaped response data before inspecting the API error fields. */
function isRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null;
}

/** Turn a response body (expected: `public-error-response`) into an ApiError. */
export function parseErrorBody(status: number, body: unknown): ApiError {
  let details: ErrorDetail[] = [];
  let requestId: string | undefined;
  if (isRecord(body)) {
    if (Array.isArray(body.details)) {
      details = body.details.filter(
        (d): d is ErrorDetail =>
          isRecord(d) && typeof d.code === "string" && typeof d.message === "string",
      );
    }
    if (typeof body.request_id === "string") requestId = body.request_id;
  }
  let code: string | undefined = details[0]?.code;
  if (code === undefined) code = status === 429 ? "rate_limited" : "unknown";
  return new ApiError(status, code, details, requestId);
}

/**
 * An id in the URL that names nothing: 404, or 422 `invalid_parameters` (the API's answer for a
 * malformed, non-32-hex id). Pages with a session or report id show the same "not found" for both.
 */
export function isNotFoundError(err: unknown): boolean {
  return err instanceof ApiError && (err.status === 404 || (err.status === 422 && err.code === "invalid_parameters"));
}

/** Like `describeError`, but a not-found-style error (see `isNotFoundError`) always reads as `not_found`. */
export function describeLookupError(err: unknown, ctx: MessageContext = {}): ErrorDescription {
  const d = describeError(err, ctx);
  return isNotFoundError(err) ? { ...d, code: "not_found", message: messageForCode("not_found") } : d;
}

export interface ErrorDescription {
  code: string;
  message: string;
  requestId?: string;
}

/** Present a local message and request reference for API failures, with generic copy for other exceptions. */
export function describeError(err: unknown, ctx: MessageContext = {}): ErrorDescription {
  if (err instanceof ApiError) {
    return {
      code: err.code,
      message: messageForCode(err.code, ctx),
      requestId: err.requestId,
    };
  }
  return { code: "unknown", message: GENERIC_MESSAGE, requestId: undefined };
}

/** What the shared recovery screen may show for a failure: an HTTP status and a request reference, never the message. */
export function recoveryDetails(error: unknown, status?: number): { status?: number; reference?: string } {
  if (error instanceof ApiError) return { status: error.status, reference: error.requestId };
  return { status };
}

/** Opt in only for essential page reads. Background failures keep usable cached content. */
export function pageLoadError(error: Error, query: { state: { data: unknown } }): boolean {
  return query.state.data === undefined && (!(error instanceof ApiError) || error.status >= 500);
}
