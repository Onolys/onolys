import { errorCode } from "@ds/auth/errors";
import type { Reason } from "./events";

const reasonsByCode = new Map<string, Reason>([
  ["auth/invalid-credential", "invalid_credentials"],
  ["auth/invalid-login-credentials", "invalid_credentials"],
  ["auth/invalid-email", "invalid_credentials"],
  ["auth/wrong-password", "invalid_credentials"],
  ["auth/user-not-found", "invalid_credentials"],
  ["auth/missing-email", "invalid_credentials"],
  ["auth/missing-password", "invalid_credentials"],
  ["auth/email-already-in-use", "email_in_use"],
  ["auth/account-exists-with-different-credential", "email_in_use"],
  ["auth/weak-password", "weak_password"],
  ["auth/popup-closed-by-user", "popup_closed"],
  ["auth/cancelled-popup-request", "popup_closed"],
  ["auth/network-request-failed", "network"],
  ["upload_network", "network"],
  ["upload_timeout", "network"],
  ["upload_target_expired", "network"],
  ["auth/internal-error", "upstream"],
  ["email/unavailable", "upstream"],
  ["email_unavailable", "upstream"],
  ["upstream_unavailable", "upstream"],
  ["deadline_exceeded", "upstream"],
  ["upload_unavailable", "upstream"],
  ["upload_rejected", "upstream"],
  ["auth/quota-exceeded", "upstream"],
  ["transcription_failed", "upstream"],
  ["internal_error", "upstream"],
  ["output_invalid", "upstream"],
  ["run_failed", "upstream"],
  ["monthly_cap_reached", "cap_reached"],
  ["interview_cap_reached", "cap_reached"],
  ["rate_limited", "cap_reached"],
  ["auth/too-many-requests", "cap_reached"],
  ["unsupported_audio", "invalid_file"],
  ["unsupported_media_type", "invalid_file"],
  ["audio_too_large", "invalid_file"],
  ["audio_too_long", "invalid_file"],
  ["audio_unreadable", "invalid_file"],
  ["empty_transcript", "invalid_file"],
  ["transcript_invalid", "invalid_file"],
  ["transcript_too_large", "invalid_file"],
  ["body_too_large", "invalid_file"],
  ["session_too_long", "invalid_file"],
  ["interview_too_long", "invalid_file"],
  ["no_speech", "invalid_file"],
  ["speakers_not_separated", "invalid_file"],
  ["invalid_coded_span", "invalid_input"],
  ["rating_invalid", "invalid_input"],
  ["not_found", "invalid_state"],
  ["invalid_state", "invalid_state"],
  ["conflict", "invalid_state"],
  ["rating_final", "invalid_state"],
  ["auth/invalid-action-code", "invalid_state"],
  ["auth/expired-action-code", "invalid_state"],
  ["unauthenticated", "not_allowed"],
  ["forbidden", "not_allowed"],
  ["email_unverified", "not_allowed"],
  ["feature_disabled", "not_allowed"],
  ["auth/operation-not-allowed", "not_allowed"],
  ["auth/requires-recent-login", "not_allowed"],
  ["auth/user-token-expired", "not_allowed"],
  ["auth/user-disabled", "not_allowed"],
  ["auth/popup-blocked", "browser_blocked"],
  ["auth/web-storage-unsupported", "browser_blocked"],
  ["auth/operation-not-supported-in-this-environment", "browser_blocked"],
]);

/** Classify a known auth or API error code without sending the original code or message. */
export function reasonForError(error: unknown): Reason {
  try {
    const code = typeof error === "string" ? error : errorCode(error);
    return reasonsByCode.get(code ?? "") ?? "other";
  } catch {
    return "other";
  }
}
