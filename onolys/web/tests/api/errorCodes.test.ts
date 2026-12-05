import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { uploadLimits } from "tests/helpers/api";
import { ApiError } from "@/api/errors";
import {
  ClientErrorCode,
  ApiErrorCode,
  GENERIC_MESSAGE,
  LiveErrorCode,
  errorCodeOf,
  failsTranscription,
  hasErrorCode,
  isUploadLimitError,
  liveMessageFor,
  messageFor,
} from "@/api/errorCodes";

const schema = JSON.parse(
  readFileSync(
    resolve(process.cwd(), "../../docs/contracts/public/errors/public-error-response.schema.json"),
    "utf8",
  ),
);

/** Every code the public contract can send; the web maps each to plain copy or the generic message. */
const ERROR_CODES: string[] = schema.properties.details.items.properties.code.enum;

const FEATURE_DISABLED_MESSAGE = "This feature isn't available for your account right now.";

describe("ApiErrorCode", () => {
  it("lists exactly the codes of the public error schema", () => {
    expect([...Object.values(ApiErrorCode)].sort()).toEqual([...ERROR_CODES].sort());
  });

  it("names every code by its upper-case wire value", () => {
    for (const [name, value] of Object.entries(ApiErrorCode)) expect(name).toBe(value.toUpperCase());
  });

  it("does not reuse a wire value for a client-only code", () => {
    const api = new Set<string>(Object.values(ApiErrorCode));
    for (const value of Object.values(ClientErrorCode)) expect(api.has(value)).toBe(false);
  });
});

describe("messageFor", () => {
  it.each(ERROR_CODES)("has a plain, non-empty message for %s", (code) => {
    const msg = messageFor(code);
    expect(msg.length).toBeGreaterThan(10);
    // plain text: no code names, no HTTP jargon
    expect(msg).not.toContain(code);
    expect(msg).not.toMatch(/\b(4\d\d|5\d\d)\b/);
  });

  it("uses the exact copy the spec names for the transcription codes", () => {
    expect(messageFor("no_speech")).toBe("We couldn't hear enough speech in this recording");
    expect(messageFor("speakers_not_separated")).toBe(
      "We couldn't tell the two speakers apart in this recording",
    );
    expect(messageFor("transcription_failed")).toBe("Transcription didn't finish");
  });

  it("says this month and gives the reset date for the monthly cap codes when known", () => {
    expect(messageFor("monthly_cap_reached", { resetsAt: "Dec 1, 2026" })).toBe(
      "You've reached this month's limit. It resets on Dec 1, 2026.",
    );
    expect(messageFor("interview_cap_reached", { resetsAt: "Dec 1, 2026" })).toBe(
      "You've reached this month's AI interview limit. It resets on Dec 1, 2026.",
    );
    expect(messageFor("monthly_cap_reached")).toContain("this month's limit");
    expect(messageFor("interview_cap_reached")).toContain("this month's AI interview limit");
  });

  it("uses served limits when known and actionable generic copy when unavailable", () => {
    const limits = uploadLimits({ transcript_max_bytes: 2 * 1024 * 1024, transcript_min_words: 75 });
    expect(messageFor("transcript_too_large", { limits })).toContain("over 2 MB");
    expect(messageFor("empty_transcript", { limits })).toContain("at least 75 words");
    expect(messageFor("transcript_too_large")).toContain("Upload a smaller file.");
    expect(messageFor("empty_transcript")).toContain("Upload a longer transcript.");
    expect(messageFor("audio_too_long", { limits })).toBe(
      "This recording is too long to upload. Upload a shorter recording.",
    );
    expect(messageFor("audio_too_long", { audioDurationLimit: 1200 })).toBe(
      "Recordings can be up to 20 minutes long. Upload a shorter recording.",
    );
  });

  it("feature_disabled has its own plain message that reads sensibly alone", () => {
    expect(messageFor("feature_disabled")).toBe(FEATURE_DISABLED_MESSAGE);
  });

  it("no_access tells the user to contact us", () => {
    expect(messageFor("no_access")).toBe("You don't have access yet. Contact us.");
  });

  it("has the interview cap copy", () => {
    expect(messageFor("interview_cap_reached")).toBe("You've reached this month's AI interview limit.");
  });

  it("email_unverified: points the user at email verification", () => {
    expect(messageFor("email_unverified")).toBe(
      "Verify your email address to continue. Open Verify email from the menu.",
    );
  });

  it("falls back to the generic message for unknown codes", () => {
    expect(messageFor("something_new")).toBe(GENERIC_MESSAGE);
    expect(messageFor(undefined)).toBe(GENERIC_MESSAGE);
  });
});

describe("known-code guards", () => {
  it("does not treat inherited object keys as known codes", () => {
    for (const c of ["toString", "constructor", "__proto__", "hasOwnProperty"]) {
      expect(messageFor(c)).toBe(GENERIC_MESSAGE);
    }
  });

  it("new internal codes read as the generic message", () => {
    for (const c of ["output_invalid", "deadline_exceeded", "run_failed", "provider_credits_exhausted", "clinician_detection_failed"]) {
      expect(messageFor(c)).toBe(GENERIC_MESSAGE);
    }
  });
});

describe("session_too_long copy (C20)", () => {
  it("speaks to web users, not API users", () => {
    const msg = messageFor("session_too_long");
    expect(msg).not.toMatch(/coded_span|API/);
    expect(msg).toMatch(/shorter/i);
    expect(msg).toMatch(/narrower coded span/i);
    expect(messageFor("session_too_long", { limits: uploadLimits() })).toMatch(/over 25 minutes\./);
  });
});

describe("messageFor for every code", () => {
  it.each([...Object.values(ClientErrorCode)])("has a message for the web's own code %s", (code) => {
    expect(messageFor(code).length).toBeGreaterThan(10);
  });

  it("gives the web's own copy, never the code name, for unknown, empty and null codes", () => {
    for (const c of ["something_new", "", null, undefined]) expect(messageFor(c)).toBe(GENERIC_MESSAGE);
  });
});

describe("errorCodeOf", () => {
  it("reads the code from an ApiError, a status doc, a session detail and a bare string", () => {
    expect(errorCodeOf(new ApiError(422, ApiErrorCode.NO_SPEECH, []))).toBe(ApiErrorCode.NO_SPEECH);
    expect(errorCodeOf({ error_code: ApiErrorCode.AUDIO_UNREADABLE })).toBe(ApiErrorCode.AUDIO_UNREADABLE);
    expect(errorCodeOf({ error: { code: ApiErrorCode.MONTHLY_CAP_REACHED } })).toBe(ApiErrorCode.MONTHLY_CAP_REACHED);
    expect(errorCodeOf(ApiErrorCode.INVALID_STATE)).toBe(ApiErrorCode.INVALID_STATE);
  });

  it("returns undefined when there is no string code", () => {
    for (const v of [undefined, null, 5, {}, { code: 42 }, { error_code: null }, { error: null }, { error: { code: 1 } }, new Error("x")]) {
      expect(errorCodeOf(v)).toBeUndefined();
    }
  });

  it("hasErrorCode compares the code from any shape", () => {
    expect(hasErrorCode(new ApiError(409, ApiErrorCode.RATING_FINAL, []), ApiErrorCode.RATING_FINAL)).toBe(true);
    expect(hasErrorCode(new ApiError(409, ApiErrorCode.CONFLICT, []), ApiErrorCode.RATING_FINAL)).toBe(false);
    expect(hasErrorCode(undefined, ApiErrorCode.RATING_FINAL)).toBe(false);
  });
});

describe("code flags", () => {
  it("marks the codes that fail a session at Transcribe", () => {
    const flagged = Object.values(ApiErrorCode).filter(failsTranscription);
    expect(flagged.sort()).toEqual(
      [ApiErrorCode.NO_SPEECH, ApiErrorCode.SPEAKERS_NOT_SEPARATED, ApiErrorCode.TRANSCRIPTION_FAILED].sort(),
    );
    expect(failsTranscription(null)).toBe(false);
    expect(failsTranscription("constructor")).toBe(false);
  });

  it("marks the codes whose copy can name the served upload limits", () => {
    const flagged = Object.values(ApiErrorCode).filter(isUploadLimitError);
    expect(flagged.sort()).toEqual(
      [
        ApiErrorCode.TRANSCRIPT_TOO_LARGE,
        ApiErrorCode.EMPTY_TRANSCRIPT,
        ApiErrorCode.UNSUPPORTED_AUDIO,
        ApiErrorCode.AUDIO_TOO_LARGE,
        ApiErrorCode.SESSION_TOO_LONG,
        ApiErrorCode.INTERVIEW_TOO_LONG,
      ].sort(),
    );
    expect(isUploadLimitError(undefined)).toBe(false);
  });
});

describe("liveMessageFor", () => {
  it.each(Object.values(LiveErrorCode))("has a message for %s", (code) => {
    expect(liveMessageFor(code).length).toBeGreaterThan(10);
  });

  it("reads any other code, or none, as a relay error", () => {
    for (const c of ["invalid_state", "constructor", null, undefined]) {
      expect(liveMessageFor(c)).toBe(liveMessageFor(LiveErrorCode.RELAY_ERROR));
    }
  });
});
