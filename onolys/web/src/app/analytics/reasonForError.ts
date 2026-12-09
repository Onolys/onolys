import { AuthErrorCode } from "@ds/auth/errors";
import { ClientErrorCode, ErrorCode, errorCodeOf } from "../../api/errorCodes";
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
  [ErrorCode.EMAIL_UNAVAILABLE, "upstream"],
  [ErrorCode.UPSTREAM_UNAVAILABLE, "upstream"],
  [ErrorCode.DEADLINE_EXCEEDED, "upstream"],
  [ClientErrorCode.UPLOAD_UNAVAILABLE, "upstream"],
  [ClientErrorCode.UPLOAD_REJECTED, "upstream"],
  [AuthErrorCode.QUOTA_EXCEEDED, "upstream"],
  [ErrorCode.TRANSCRIPTION_FAILED, "upstream"],
  [ErrorCode.INTERNAL_ERROR, "upstream"],
  [ErrorCode.OUTPUT_INVALID, "upstream"],
  [ErrorCode.RUN_FAILED, "upstream"],
  [ErrorCode.PROVIDER_CREDITS_EXHAUSTED, "upstream"],
  [ErrorCode.MONTHLY_CAP_REACHED, "cap_reached"],
  [ErrorCode.INTERVIEW_CAP_REACHED, "cap_reached"],
  [ErrorCode.RATE_LIMITED, "cap_reached"],
  [AuthErrorCode.TOO_MANY_REQUESTS, "cap_reached"],
  [ErrorCode.UNSUPPORTED_AUDIO, "invalid_file"],
  [ErrorCode.UNSUPPORTED_MEDIA_TYPE, "invalid_file"],
  [ErrorCode.AUDIO_TOO_LARGE, "invalid_file"],
  [ErrorCode.AUDIO_TOO_LONG, "invalid_file"],
  [ErrorCode.AUDIO_UNREADABLE, "invalid_file"],
  [ErrorCode.EMPTY_TRANSCRIPT, "invalid_file"],
  [ErrorCode.TRANSCRIPT_INVALID, "invalid_file"],
  [ErrorCode.TRANSCRIPT_TOO_LARGE, "invalid_file"],
  [ErrorCode.BODY_TOO_LARGE, "invalid_file"],
  [ErrorCode.SESSION_TOO_LONG, "invalid_file"],
  [ErrorCode.INTERVIEW_TOO_LONG, "invalid_file"],
  [ErrorCode.NO_SPEECH, "invalid_file"],
  [ErrorCode.SPEAKERS_NOT_SEPARATED, "invalid_file"],
  [ErrorCode.INVALID_CODED_SPAN, "invalid_input"],
  [ErrorCode.RATING_INVALID, "invalid_input"],
  [ErrorCode.NOT_FOUND, "invalid_state"],
  [ErrorCode.INVALID_STATE, "invalid_state"],
  [ErrorCode.CONFLICT, "invalid_state"],
  [ErrorCode.RATING_FINAL, "invalid_state"],
  [AuthErrorCode.INVALID_ACTION_CODE, "invalid_state"],
  [AuthErrorCode.EXPIRED_ACTION_CODE, "invalid_state"],
  [ErrorCode.UNAUTHENTICATED, "not_allowed"],
  [ErrorCode.FORBIDDEN, "not_allowed"],
  [ErrorCode.EMAIL_UNVERIFIED, "not_allowed"],
  [ErrorCode.FEATURE_DISABLED, "not_allowed"],
  [ErrorCode.NO_ACCESS, "not_allowed"],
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
