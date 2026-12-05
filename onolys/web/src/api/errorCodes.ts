/**
 * The one place the web reads error codes. The API sends `{code, message, ...}`; the web never shows the
 * server text. It picks its own copy and handling from the code alone, here.
 *
 * - `ApiErrorCode`: every code the API can send, checked against `SchemaErrorCode` from the generated
 *   schema (a code removed from the API is a type error, and so is one added but not listed).
 * - `ClientErrorCode`: codes the web raises itself (upload transfer failures, unknown).
 * - `LiveErrorCode`: codes for the live-interview relay connection.
 * - `PRESENTATION`: one entry per code with the user message and handling flags. Messages never include
 *   server text or instance values (no PHI in error messages).
 * - Helpers: `errorCodeOf`, `hasErrorCode`, `messageFor`, `isUploadLimitError`, `failsTranscription`, `liveMessageFor`.
 *
 * Firebase `auth/...` codes come from another source and live in `design-system/auth/errors.ts`, same pattern.
 */
import { errorCode as providerCode } from "../design-system/auth/errors";
import type { components } from "./schema";
import type { UploadLimits } from "./types";
import { formatMinutes, formatUploadSize, formatUploadTypes } from "./uploadLimits";

/** Every code in the API's public error response, as generated from the OpenAPI schema. */
export type SchemaErrorCode = components["schemas"]["ErrorDetailModel"]["code"];

export const ApiErrorCode = {
  UNSUPPORTED_MEDIA_TYPE: "unsupported_media_type",
  EMPTY_TRANSCRIPT: "empty_transcript",
  INVALID_CODED_SPAN: "invalid_coded_span",
  SESSION_TOO_LONG: "session_too_long",
  TRANSCRIPT_INVALID: "transcript_invalid",
  TRANSCRIPT_TOO_LARGE: "transcript_too_large",
  INVALID_PARAMETERS: "invalid_parameters",
  OUTPUT_INVALID: "output_invalid",
  BODY_TOO_LARGE: "body_too_large",
  RATE_LIMITED: "rate_limited",
  NOT_FOUND: "not_found",
  METHOD_NOT_ALLOWED: "method_not_allowed",
  CORS_REJECTED: "cors_rejected",
  REQUEST_REJECTED: "request_rejected",
  UPSTREAM_UNAVAILABLE: "upstream_unavailable",
  DEADLINE_EXCEEDED: "deadline_exceeded",
  INTERNAL_ERROR: "internal_error",
  RUN_FAILED: "run_failed",
  UNAUTHENTICATED: "unauthenticated",
  FORBIDDEN: "forbidden",
  INVALID_STATE: "invalid_state",
  RATING_FINAL: "rating_final",
  UNSUPPORTED_AUDIO: "unsupported_audio",
  AUDIO_TOO_LONG: "audio_too_long",
  AUDIO_TOO_LARGE: "audio_too_large",
  AUDIO_UNREADABLE: "audio_unreadable",
  NO_SPEECH: "no_speech",
  SPEAKERS_NOT_SEPARATED: "speakers_not_separated",
  TRANSCRIPTION_FAILED: "transcription_failed",
  RATING_INVALID: "rating_invalid",
  MONTHLY_CAP_REACHED: "monthly_cap_reached",
  INTERVIEW_CAP_REACHED: "interview_cap_reached",
  EMAIL_UNVERIFIED: "email_unverified",
  CONFLICT: "conflict",
  INTERVIEW_TOO_LONG: "interview_too_long",
  EMAIL_UNAVAILABLE: "email_unavailable",
  FEATURE_DISABLED: "feature_disabled",
  NO_ACCESS: "no_access",
  PROVIDER_CREDITS_EXHAUSTED: "provider_credits_exhausted",
  CLINICIAN_DETECTION_FAILED: "clinician_detection_failed",
  EMAIL_UNCONFIGURED: "email_unconfigured",
  EMAIL_SEND_FAILED: "email_send_failed",
  AUTH_LINKS_FAILED: "auth_links_failed",
  ENQUEUE_FAILED: "enqueue_failed",
  CONFIGURATION_ERROR: "configuration_error",
  ATTEMPTS_EXHAUSTED: "attempts_exhausted",
  SCHEDULER_ERROR: "scheduler_error",
} as const satisfies Record<string, SchemaErrorCode>;
export type ApiErrorCode = (typeof ApiErrorCode)[keyof typeof ApiErrorCode];

/** Compile-time exhaustiveness: this fails to type-check if the schema has a code that `ApiErrorCode` leaves out. */
type AssertNever<T extends never> = T;
export type ErrorCodeCoverage = AssertNever<Exclude<SchemaErrorCode, ApiErrorCode>>;

/** Codes the web raises itself: a failed upload transfer to storage, and "no usable code". */
export const ClientErrorCode = {
  UNKNOWN: "unknown",
  UPLOAD_NETWORK: "upload_network",
  UPLOAD_TIMEOUT: "upload_timeout",
  UPLOAD_TARGET_EXPIRED: "upload_target_expired",
  UPLOAD_UNAVAILABLE: "upload_unavailable",
  UPLOAD_REJECTED: "upload_rejected",
} as const;
export type ClientErrorCode = (typeof ClientErrorCode)[keyof typeof ClientErrorCode];

/** Codes for the live-interview connection: the relay's close codes plus the web's own connection states. */
export const LiveErrorCode = {
  CONNECTION_LOST: "connection_lost",
  SIGNED_OUT: "signed_out",
  NOT_FOUND: "not_found",
  NOT_LIVE: "not_live",
  RELAY_ERROR: "relay_error",
} as const;
export type LiveErrorCode = (typeof LiveErrorCode)[keyof typeof LiveErrorCode];

export const GENERIC_MESSAGE = "Something went wrong. Please try again.";

/** Per-session context that lets a message say more than its fixed copy. */
export interface MessageContext {
  /** Reset date for the monthly cap codes, already formatted. */
  resetsAt?: string;
  limits?: UploadLimits;
  /** Exact duration used for the current check. Other sessions can use another STT provider. */
  audioDurationLimit?: number;
}

/** What the web shows and does for one code. */
interface Presentation {
  /** Fixed copy used when no context applies. */
  message: string;
  /** Copy that names the served upload limits, used when they are known. */
  withLimits?: (limits: UploadLimits) => string;
  /** Copy that names the date a monthly cap resets. */
  withReset?: (resetsAt: string) => string;
  /** Copy that names the longest recording allowed, in seconds. */
  withDuration?: (limitSeconds: number) => string;
  /** A session that fails with this code failed at its Transcribe step. */
  transcribeFailure?: true;
}

/** Keep the user copy for server-side failures generic: internal detail never reaches the user. */
const GENERIC: Presentation = { message: GENERIC_MESSAGE };

const PRESENTATION: Record<ApiErrorCode | ClientErrorCode, Presentation> = {
  [ApiErrorCode.TRANSCRIPT_INVALID]: { message: "We couldn't read this transcript. Check its format and upload it again." },
  [ApiErrorCode.TRANSCRIPT_TOO_LARGE]: {
    message: "This transcript is larger than the upload limit. Upload a smaller file.",
    withLimits: (limits) =>
      `This transcript is over ${formatUploadSize(limits.transcript_max_bytes)}. Upload a smaller file.`,
  },
  [ApiErrorCode.EMPTY_TRANSCRIPT]: {
    message: "The transcript needs more dialogue. Upload a longer transcript.",
    withLimits: (limits) =>
      `The transcript needs at least ${limits.transcript_min_words.toLocaleString("en-US")} words. Upload a longer transcript.`,
  },
  [ApiErrorCode.SESSION_TOO_LONG]: {
    message:
      "This session is too long to code. Upload a shorter recording or transcript, or set a narrower coded span on New session.",
    withLimits: (limits) =>
      `The coded part is over ${formatMinutes(limits.coded_max_duration_s)} minutes. Upload a shorter recording or transcript, or set a narrower coded span on New session.`,
  },
  [ApiErrorCode.INVALID_CODED_SPAN]: { message: "The coded range is invalid. Check the range and try again." },
  [ApiErrorCode.UNSUPPORTED_AUDIO]: {
    message: "We can't use this file type. Choose a supported recording format.",
    withLimits: (limits) =>
      `We can't use this file type. Choose a recording in ${formatUploadTypes(limits.extensions)} format.`,
  },
  [ApiErrorCode.AUDIO_TOO_LONG]: {
    message: "This recording is too long to upload. Upload a shorter recording.",
    withDuration: (limitSeconds) =>
      `Recordings can be up to ${formatMinutes(limitSeconds)} minutes long. Upload a shorter recording.`,
  },
  [ApiErrorCode.AUDIO_TOO_LARGE]: {
    message: "This recording is larger than the upload limit. Upload a smaller file.",
    withLimits: (limits) => `This file is over ${formatUploadSize(limits.max_bytes)}. Upload a smaller file.`,
  },
  [ApiErrorCode.AUDIO_UNREADABLE]: { message: "We couldn't read this audio file. Try exporting it again." },
  [ClientErrorCode.UPLOAD_NETWORK]: {
    message: "The connection dropped during the upload. Check your connection and try again.",
  },
  [ClientErrorCode.UPLOAD_TIMEOUT]: { message: "The upload timed out. Try uploading again." },
  [ClientErrorCode.UPLOAD_TARGET_EXPIRED]: { message: "The upload link expired. Retry the upload to get a new link." },
  [ClientErrorCode.UPLOAD_UNAVAILABLE]: { message: "The upload service is busy right now. Try again in a minute." },
  [ClientErrorCode.UPLOAD_REJECTED]: { message: "The upload service rejected this recording. Try uploading again." },
  [ApiErrorCode.NO_SPEECH]: { message: "We couldn't hear enough speech in this recording", transcribeFailure: true },
  [ApiErrorCode.SPEAKERS_NOT_SEPARATED]: {
    message: "We couldn't tell the two speakers apart in this recording",
    transcribeFailure: true,
  },
  [ApiErrorCode.TRANSCRIPTION_FAILED]: { message: "Transcription didn't finish", transcribeFailure: true },
  [ApiErrorCode.RATING_INVALID]: { message: "Some of your rating needs a change. Review the card and try again." },
  [ApiErrorCode.UPSTREAM_UNAVAILABLE]: {
    message: "A service we depend on is busy right now. Please try again in a minute.",
  },
  [ApiErrorCode.MONTHLY_CAP_REACHED]: {
    message: "You've reached this month's limit.",
    withReset: (resetsAt) => `You've reached this month's limit. It resets on ${resetsAt}.`,
  },
  [ApiErrorCode.INTERVIEW_CAP_REACHED]: {
    message: "You've reached this month's AI interview limit.",
    withReset: (resetsAt) => `You've reached this month's AI interview limit. It resets on ${resetsAt}.`,
  },
  [ApiErrorCode.EMAIL_UNVERIFIED]: {
    message: "Verify your email address to continue. Open Verify email from the menu.",
  },
  [ApiErrorCode.INVALID_STATE]: {
    message: "That isn't possible at this stage of the session. Refresh and try again.",
  },
  [ApiErrorCode.RATE_LIMITED]: { message: "You're going a little fast. Wait a moment and try again." },
  [ApiErrorCode.UNAUTHENTICATED]: { message: "Your sign-in has expired. Please sign in again." },
  [ApiErrorCode.FORBIDDEN]: { message: "You don't have access to do that." },
  [ApiErrorCode.NO_ACCESS]: { message: "You don't have access yet. Contact us." },
  [ApiErrorCode.FEATURE_DISABLED]: { message: "This feature isn't available for your account right now." },
  [ApiErrorCode.NOT_FOUND]: { message: "We couldn't find that. It may have been deleted." },
  [ApiErrorCode.INTERVIEW_TOO_LONG]: {
    message: "This interview recording is longer than allowed. Start a new practice interview.",
    withLimits: (limits) =>
      `This interview recording is longer than ${formatMinutes(limits.interview_max_duration_s)} minutes. Start a new practice interview.`,
  },
  [ApiErrorCode.RATING_FINAL]: { message: "You can't change your rating after you submit it." },
  [ApiErrorCode.CONFLICT]: { message: "That request clashes with an earlier one. Refresh and try again." },
  // Server-side and transport-level failures: no detail for the user.
  [ApiErrorCode.INTERNAL_ERROR]: GENERIC,
  [ApiErrorCode.OUTPUT_INVALID]: GENERIC,
  [ApiErrorCode.DEADLINE_EXCEEDED]: GENERIC,
  [ApiErrorCode.RUN_FAILED]: GENERIC,
  [ApiErrorCode.PROVIDER_CREDITS_EXHAUSTED]: GENERIC,
  [ApiErrorCode.CLINICIAN_DETECTION_FAILED]: GENERIC,
  [ApiErrorCode.UNSUPPORTED_MEDIA_TYPE]: GENERIC,
  [ApiErrorCode.INVALID_PARAMETERS]: GENERIC,
  [ApiErrorCode.BODY_TOO_LARGE]: GENERIC,
  [ApiErrorCode.METHOD_NOT_ALLOWED]: GENERIC,
  [ApiErrorCode.CORS_REJECTED]: GENERIC,
  [ApiErrorCode.REQUEST_REJECTED]: GENERIC,
  [ApiErrorCode.EMAIL_UNAVAILABLE]: GENERIC,
  [ApiErrorCode.EMAIL_UNCONFIGURED]: GENERIC,
  [ApiErrorCode.EMAIL_SEND_FAILED]: GENERIC,
  [ApiErrorCode.AUTH_LINKS_FAILED]: GENERIC,
  [ApiErrorCode.ENQUEUE_FAILED]: GENERIC,
  [ApiErrorCode.CONFIGURATION_ERROR]: GENERIC,
  [ApiErrorCode.ATTEMPTS_EXHAUSTED]: GENERIC,
  [ApiErrorCode.SCHEDULER_ERROR]: GENERIC,
  [ClientErrorCode.UNKNOWN]: GENERIC,
};

const LIVE_MESSAGES: Record<LiveErrorCode, string> = {
  [LiveErrorCode.CONNECTION_LOST]:
    "We lost the connection and couldn't get it back. You can still evaluate what was recorded, or discard it.",
  [LiveErrorCode.SIGNED_OUT]: "Your sign-in expired. You can still evaluate what was recorded, or discard it.",
  [LiveErrorCode.NOT_FOUND]: "This interview could not be found.",
  [LiveErrorCode.NOT_LIVE]: "This interview is no longer live.",
  [LiveErrorCode.RELAY_ERROR]: "Something went wrong with the interview connection.",
};

/** Look up a code's presentation; unknown, missing or inherited property names have none. */
function presentationOf(code: string | null | undefined): Presentation | undefined {
  return typeof code === "string" && Object.hasOwn(PRESENTATION, code)
    ? PRESENTATION[code as keyof typeof PRESENTATION]
    : undefined;
}

/**
 * Read the error code from any error shape the web handles: an `ApiError` or other `{code}` object,
 * a session status doc `{error_code}`, a session detail `{error: {code}}`, or a bare code string.
 * Returns undefined when there is none.
 */
export function errorCodeOf(err: unknown): string | undefined {
  if (typeof err === "string") return err;
  if (typeof err !== "object" || err === null) return undefined;
  const direct = providerCode(err);
  if (direct !== undefined) return direct;
  const { error_code: statusCode, error } = err as { error_code?: unknown; error?: unknown };
  if (typeof statusCode === "string") return statusCode;
  return typeof error === "object" && error !== null ? providerCode(error) : undefined;
}

/** Whether an error carries exactly this code. */
export function hasErrorCode(err: unknown, code: ApiErrorCode | ClientErrorCode): boolean {
  return errorCodeOf(err) === code;
}

/** Recognize codes whose message can include the current upload limits. */
export function isUploadLimitError(code: string | null | undefined): boolean {
  return presentationOf(code)?.withLimits !== undefined;
}

/** Whether a session that failed with this code failed at its Transcribe step. */
export function failsTranscription(code: string | null | undefined): boolean {
  return presentationOf(code)?.transcribeFailure === true;
}

/** The web's own copy for a code, using the reset date, upload limits or duration limit when given; generic for unknown codes. */
export function messageFor(code: string | null | undefined, ctx: MessageContext = {}): string {
  const p = presentationOf(code);
  if (!p) return GENERIC_MESSAGE;
  if (p.withReset && ctx.resetsAt) return p.withReset(ctx.resetsAt);
  if (p.withDuration && ctx.audioDurationLimit !== undefined) return p.withDuration(ctx.audioDurationLimit);
  if (p.withLimits && ctx.limits) return p.withLimits(ctx.limits);
  return p.message;
}

/** The copy for a live-interview connection failure; any other code reads as a relay error. */
export function liveMessageFor(code: string | null | undefined): string {
  return typeof code === "string" && Object.hasOwn(LIVE_MESSAGES, code)
    ? LIVE_MESSAGES[code as LiveErrorCode]
    : LIVE_MESSAGES[LiveErrorCode.RELAY_ERROR];
}
