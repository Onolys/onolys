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
  ])("maps AuthError %s to %s", (code, reason) => {
    expect(reasonForError(new AuthError(code))).toBe(reason);
  });

  it.each([
    ["upstream_unavailable", "upstream"],
    ["email_unavailable", "upstream"],
    ["daily_cap_reached", "cap_reached"],
    ["interview_cap_reached", "cap_reached"],
    ["unsupported_audio", "invalid_file"],
    ["audio_too_large", "invalid_file"],
    ["empty_transcript", "invalid_file"],
    ["transcript_invalid", "invalid_file"],
  ])("maps ApiError %s to %s", (code, reason) => {
    expect(reasonForError(new ApiError(422, code, []))).toBe(reason);
  });

  it.each([undefined, null, "private@clinic.org", new Error("private message"), { code: "private-user-id" }, { code: "constructor" }])(
    "falls back to other for an unrecognized error",
    (error) => { expect(reasonForError(error)).toBe("other"); },
  );

  it("falls back to other when reading the error code fails", () => {
    expect(reasonForError({ get code() { throw new Error("code unavailable"); } })).toBe("other");
  });
});
