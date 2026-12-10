/**
 * API failures as the web handles them: `ApiError`, how a response body becomes one, and the cards/messages built
 * from it. Error codes and their user copy live in `errorCodes.ts`; nothing here compares a code to a string.
 */
import type { components } from "./schema";
import { ClientErrorCode, ApiErrorCode, GENERIC_MESSAGE, hasErrorCode, messageFor, type MessageContext } from "./errorCodes";
import type { SessionStatusDoc } from "./statusListener";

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
export type FailureDoc = Partial<Pick<SessionStatusDoc, "error_code" | "error_kind" | "counted">>;

export type FailureAction = "new_session" | "upload_different";

export interface FailureView {
  action: FailureAction;
  message: string;
  /** A second sentence shown under the message, when the policy needs one. */
  note?: string;
}

const COUNTED_NOTE = "This counted toward your limit.";
const NOT_COUNTED_NOTE = "This did not count toward your limit.";
const INTERNAL_MESSAGE = "Something went wrong on our side. Please start a new session.";

/** The limit note for a failed session, straight from the server's `counted`; absent when the server did not say. */
function countedNote(counted: boolean | null | undefined): string | undefined {
  if (counted === true) return COUNTED_NOTE;
  if (counted === false) return NOT_COUNTED_NOTE;
  return undefined;
}

/**
 * What a failed session's card says and offers. The action follows the server's `error_kind`; the message is keyed by
 * error code; the limit note comes only from the server's `counted` (the refund rule lives in the API, not here).
 * No kind, or an unknown kind, reads as a permanent internal failure.
 */
export function failureView(doc: FailureDoc, ctx: MessageContext = {}): FailureView {
  const code = doc.error_code ?? undefined;
  const note = countedNote(doc.counted);
  switch (doc.error_kind) {
    case "transient":
      return { action: "new_session", message: messageFor(code, ctx), note };
    case "user_file":
      return { action: "upload_different", message: messageFor(code, ctx), note };
    default:
      return { action: "new_session", message: INTERNAL_MESSAGE, note };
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
    return messageFor(this.code);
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
  if (code === undefined) code = status === 429 ? ApiErrorCode.RATE_LIMITED : ClientErrorCode.UNKNOWN;
  return new ApiError(status, code, details, requestId);
}

/**
 * An id in the URL that names nothing: 404, or 422 `invalid_parameters` (the API's answer for a
 * malformed, non-32-hex id). Pages with a session or report id show the same "not found" for both.
 */
export function isNotFoundError(err: unknown): boolean {
  return err instanceof ApiError && (err.status === 404 || (err.status === 422 && hasErrorCode(err, ApiErrorCode.INVALID_PARAMETERS)));
}

/** Like `describeError`, but a not-found-style error (see `isNotFoundError`) always reads as `not_found`. */
export function describeLookupError(err: unknown, ctx: MessageContext = {}): ErrorDescription {
  const d = describeError(err, ctx);
  return isNotFoundError(err) ? { ...d, code: ApiErrorCode.NOT_FOUND, message: messageFor(ApiErrorCode.NOT_FOUND) } : d;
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
      message: messageFor(err.code, ctx),
      requestId: err.requestId,
    };
  }
  return { code: ClientErrorCode.UNKNOWN, message: GENERIC_MESSAGE, requestId: undefined };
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
