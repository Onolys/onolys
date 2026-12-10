import { AuthError } from "@ds/auth";
import { describe, expect, it } from "vitest";
import { ApiError } from "@/api/errors";
import { reasonForError } from "@/app/analytics/reasonForError";

describe("analytics error reasons", () => {
  it.each([
    ["auth/invalid-credential", "invalid_credentials"],
    ["auth/wrong-password", "invalid_credentials"],
    ["auth/user-not-found", "invalid_credentials"],
    ["auth/email-already-in-use", "email_in_use"],
    ["auth/weak-password", "weak_password"],
    ["auth/popup-closed-by-user", "popup_closed"],
    ["auth/cancelled-popup-request", "popup_closed"],
    ["auth/network-request-failed", "network"],
    ["email/unavailable", "upstream"],
    ["auth/missing-email", "invalid_credentials"],
    ["auth/missing-password", "invalid_credentials"],
    ["auth/too-many-requests", "cap_reached"],
    ["auth/quota-exceeded", "upstream"],
    ["auth/popup-blocked", "browser_blocked"],
    ["auth/web-storage-unsupported", "browser_blocked"],
    ["auth/operation-not-supported-in-this-environment", "browser_blocked"],
    ["auth/operation-not-allowed", "not_allowed"],
    ["auth/requires-recent-login", "not_allowed"],
    ["auth/user-token-expired", "not_allowed"],
    ["auth/user-disabled", "not_allowed"],
    ["auth/invalid-action-code", "invalid_state"],
    ["auth/expired-action-code", "invalid_state"],
  ])("maps AuthError %s to %s", (code, reason) => {
    expect(reasonForError(new AuthError(code))).toBe(reason);
  });

  it.each([
    ["upstream_unavailable", "upstream"],
    ["email_unavailable", "upstream"],
    ["monthly_cap_reached", "cap_reached"],
    ["interview_cap_reached", "cap_reached"],
    ["unsupported_audio", "invalid_file"],
    ["audio_too_large", "invalid_file"],
    ["session_too_long", "invalid_file"],
    ["interview_too_long", "invalid_file"],
    ["no_speech", "invalid_file"],
    ["speakers_not_separated", "invalid_file"],
    ["invalid_coded_span", "invalid_input"],
    ["rating_invalid", "invalid_input"],
    ["change_goal_required", "invalid_input"],
    ["upload_target_expired", "network"],
    ["upload_rejected", "upstream"],
    ["transcription_failed", "upstream"],
    ["internal_error", "upstream"],
    ["output_invalid", "upstream"],
    ["run_failed", "upstream"],
    ["provider_credits_exhausted", "upstream"],
    ["rate_limited", "cap_reached"],
    ["unauthenticated", "not_allowed"],
    ["forbidden", "not_allowed"],
    ["email_unverified", "not_allowed"],
    ["feature_disabled", "not_allowed"],
    ["no_access", "not_allowed"],
    ["not_found", "invalid_state"],
    ["invalid_state", "invalid_state"],
    ["conflict", "invalid_state"],
    ["rating_final", "invalid_state"],
  ])("maps ApiError %s to %s", (code, reason) => {
    expect(reasonForError(new ApiError(422, code, []))).toBe(reason);
  });

  it("maps clinician detection failures from the session status document", () => {
    expect(reasonForError({ error_code: "clinician_detection_failed" })).toBe("upstream");
  });

  it.each([undefined, null, "private@clinic.org", new Error("private message"), { code: "private-user-id" }, { code: "constructor" }])(
    "falls back to other for an unrecognized error",
    (error) => { expect(reasonForError(error)).toBe("other"); },
  );

  it("falls back to other when reading the error code fails", () => {
    expect(reasonForError({ get code() { throw new Error("code unavailable"); } })).toBe("other");
  });
});
