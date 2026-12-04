import { errorCode } from "@ds/auth/errors";
import type { Reason } from "./events";

const reasonsByCode = new Map<string, Reason>([
  ["auth/invalid-credential", "invalid_credentials"],
  ["auth/invalid-login-credentials", "invalid_credentials"],
  ["auth/invalid-email", "invalid_credentials"],
  ["auth/wrong-password", "invalid_credentials"],
  ["auth/user-not-found", "invalid_credentials"],
  ["auth/email-already-in-use", "email_in_use"],
  ["auth/account-exists-with-different-credential", "email_in_use"],
  ["auth/weak-password", "weak_password"],
  ["auth/popup-closed-by-user", "popup_closed"],
  ["auth/cancelled-popup-request", "popup_closed"],
  ["auth/network-request-failed", "network"],
  ["upload_network", "network"],
  ["upload_timeout", "network"],
  ["auth/internal-error", "upstream"],
  ["email/unavailable", "upstream"],
  ["email_unavailable", "upstream"],
  ["upstream_unavailable", "upstream"],
  ["deadline_exceeded", "upstream"],
  ["upload_unavailable", "upstream"],
  ["daily_cap_reached", "cap_reached"],
  ["interview_cap_reached", "cap_reached"],
  ["unsupported_audio", "invalid_file"],
  ["unsupported_media_type", "invalid_file"],
  ["audio_too_large", "invalid_file"],
  ["audio_too_long", "invalid_file"],
  ["audio_unreadable", "invalid_file"],
  ["empty_transcript", "invalid_file"],
  ["transcript_invalid", "invalid_file"],
  ["transcript_too_large", "invalid_file"],
  ["body_too_large", "invalid_file"],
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
