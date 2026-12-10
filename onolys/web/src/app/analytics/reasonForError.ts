import { AuthErrorCode } from "@ds/auth/errors";
import { ClientErrorCode, ApiErrorCode, errorCodeOf } from "../../api/errorCodes";
import type { Reason } from "./events";

const reasonsByCode = new Map<string, Reason>([
  [AuthErrorCode.INVALID_CREDENTIAL, "invalid_credentials"],
  [AuthErrorCode.INVALID_LOGIN_CREDENTIALS, "invalid_credentials"],
  [AuthErrorCode.INVALID_EMAIL, "invalid_credentials"],
  [AuthErrorCode.WRONG_PASSWORD, "invalid_credentials"],
  [AuthErrorCode.USER_NOT_FOUND, "invalid_credentials"],
  [AuthErrorCode.MISSING_EMAIL, "invalid_credentials"],
  [AuthErrorCode.MISSING_PASSWORD, "invalid_credentials"],
  [AuthErrorCode.EMAIL_ALREADY_IN_USE, "email_in_use"],
  [AuthErrorCode.ACCOUNT_EXISTS_WITH_DIFFERENT_CREDENTIAL, "email_in_use"],
  [AuthErrorCode.WEAK_PASSWORD, "weak_password"],
  [AuthErrorCode.POPUP_CLOSED_BY_USER, "popup_closed"],
  [AuthErrorCode.CANCELLED_POPUP_REQUEST, "popup_closed"],
  [AuthErrorCode.NETWORK_REQUEST_FAILED, "network"],
  [ClientErrorCode.UPLOAD_NETWORK, "network"],
  [ClientErrorCode.UPLOAD_TIMEOUT, "network"],
  [ClientErrorCode.UPLOAD_TARGET_EXPIRED, "network"],
  [AuthErrorCode.INTERNAL_ERROR, "upstream"],
  [AuthErrorCode.EMAIL_UNAVAILABLE, "upstream"],
  [ApiErrorCode.EMAIL_UNAVAILABLE, "upstream"],
  [ApiErrorCode.UPSTREAM_UNAVAILABLE, "upstream"],
  [ApiErrorCode.DEADLINE_EXCEEDED, "upstream"],
  [ClientErrorCode.UPLOAD_UNAVAILABLE, "upstream"],
  [ClientErrorCode.UPLOAD_REJECTED, "upstream"],
  [AuthErrorCode.QUOTA_EXCEEDED, "upstream"],
  [ApiErrorCode.TRANSCRIPTION_FAILED, "upstream"],
  [ApiErrorCode.INTERNAL_ERROR, "upstream"],
  [ApiErrorCode.OUTPUT_INVALID, "upstream"],
  [ApiErrorCode.RUN_FAILED, "upstream"],
  [ApiErrorCode.PROVIDER_CREDITS_EXHAUSTED, "upstream"],
  [ApiErrorCode.MONTHLY_CAP_REACHED, "cap_reached"],
  [ApiErrorCode.INTERVIEW_CAP_REACHED, "cap_reached"],
  [ApiErrorCode.RATE_LIMITED, "cap_reached"],
  [AuthErrorCode.TOO_MANY_REQUESTS, "cap_reached"],
  [ApiErrorCode.UNSUPPORTED_AUDIO, "invalid_file"],
  [ApiErrorCode.UNSUPPORTED_MEDIA_TYPE, "invalid_file"],
  [ApiErrorCode.AUDIO_TOO_LARGE, "invalid_file"],
  [ApiErrorCode.AUDIO_TOO_LONG, "invalid_file"],
  [ApiErrorCode.AUDIO_UNREADABLE, "invalid_file"],
  [ApiErrorCode.EMPTY_TRANSCRIPT, "invalid_file"],
  [ApiErrorCode.TRANSCRIPT_INVALID, "invalid_file"],
  [ApiErrorCode.TRANSCRIPT_TOO_LARGE, "invalid_file"],
  [ApiErrorCode.BODY_TOO_LARGE, "invalid_file"],
  [ApiErrorCode.SESSION_TOO_LONG, "invalid_file"],
  [ApiErrorCode.INTERVIEW_TOO_LONG, "invalid_file"],
  [ApiErrorCode.NO_SPEECH, "invalid_file"],
  [ApiErrorCode.SPEAKERS_NOT_SEPARATED, "invalid_file"],
  [ApiErrorCode.INVALID_CODED_SPAN, "invalid_input"],
  [ApiErrorCode.RATING_INVALID, "invalid_input"],
  [ApiErrorCode.NOT_FOUND, "invalid_state"],
  [ApiErrorCode.INVALID_STATE, "invalid_state"],
  [ApiErrorCode.CONFLICT, "invalid_state"],
  [ApiErrorCode.RATING_FINAL, "invalid_state"],
  [AuthErrorCode.INVALID_ACTION_CODE, "invalid_state"],
  [AuthErrorCode.EXPIRED_ACTION_CODE, "invalid_state"],
  [ApiErrorCode.UNAUTHENTICATED, "not_allowed"],
  [ApiErrorCode.FORBIDDEN, "not_allowed"],
  [ApiErrorCode.EMAIL_UNVERIFIED, "not_allowed"],
  [ApiErrorCode.FEATURE_DISABLED, "not_allowed"],
  [ApiErrorCode.NO_ACCESS, "not_allowed"],
  [AuthErrorCode.OPERATION_NOT_ALLOWED, "not_allowed"],
  [AuthErrorCode.REQUIRES_RECENT_LOGIN, "not_allowed"],
  [AuthErrorCode.USER_TOKEN_EXPIRED, "not_allowed"],
  [AuthErrorCode.USER_DISABLED, "not_allowed"],
  [AuthErrorCode.POPUP_BLOCKED, "browser_blocked"],
  [AuthErrorCode.WEB_STORAGE_UNSUPPORTED, "browser_blocked"],
  [AuthErrorCode.OPERATION_NOT_SUPPORTED, "browser_blocked"],
]);

/** Classify a known auth or API error code without sending the original code or message. */
export function reasonForError(error: unknown): Reason {
  try {
    const code = errorCodeOf(error);
    return reasonsByCode.get(code ?? "") ?? "other";
  } catch {
    return "other";
  }
}
