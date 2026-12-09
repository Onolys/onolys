import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import {
  ApiError,
  describeError,
  describeLookupError,
  isNotFoundError,
  failureView,
  cancelErrorMessage,
  parseErrorBody,
  pageLoadError,
} from "@/api/errors";
import { GENERIC_MESSAGE, messageFor } from "@/api/errorCodes";

const schema = JSON.parse(
  readFileSync(
    resolve(process.cwd(), "../../docs/contracts/public/errors/public-error-response.schema.json"),
    "utf8",
  ),
);

/** Every code the public contract can send; the web maps each to plain copy or the generic message. */
const ERROR_CODES: string[] = schema.properties.details.items.properties.code.enum;

const FEATURE_DISABLED_MESSAGE = "This feature isn't available for your account right now.";

const body = (status: number, code: string, extra: object = {}) => ({
  schema_version: "0.0.1",
  status,
  message: "fixed text",
  details: [{ code, message: "fixed text" }],
  request_id: "req_123",
  ...extra,
});

describe("parseErrorBody", () => {
  it.each(ERROR_CODES)("parses a public-error-response with code %s", (code) => {
    const err = parseErrorBody(422, body(422, code));
    expect(err).toBeInstanceOf(ApiError);
    expect(err.code).toBe(code);
    expect(err.status).toBe(422);
    expect(err.requestId).toBe("req_123");
    expect(err.userMessage).toBe(messageFor(code));
  });

  it("keeps per-field details (rating_invalid)", () => {
    const err = parseErrorBody(422, {
      ...body(422, "rating_invalid"),
      details: [
        { code: "rating_invalid", message: "globals.cct.reason exceeds 1000 characters" },
        { code: "rating_invalid", message: "notes exceeds 3000 characters" },
      ],
    });
    expect(err.details.map((d) => d.message)).toEqual([
      "globals.cct.reason exceeds 1000 characters",
      "notes exceeds 3000 characters",
    ]);
  });

  it("degrades to a generic error for a non-contract body", () => {
    const err = parseErrorBody(502, "<html>bad gateway</html>");
    expect(err.code).toBe("unknown");
    expect(err.userMessage).toBe(GENERIC_MESSAGE);
    expect(err.status).toBe(502);
  });

  it("shows the feature_disabled message for a 403 feature_disabled response", () => {
    const err = parseErrorBody(403, body(403, "feature_disabled"));
    expect(err).toBeInstanceOf(ApiError);
    expect(err.userMessage).toBe(FEATURE_DISABLED_MESSAGE);
    expect(describeError(err)).toMatchObject({ code: "feature_disabled", message: FEATURE_DISABLED_MESSAGE });
  });

  it("maps a bare 429 without a code to rate_limited", () => {
    expect(parseErrorBody(429, {}).code).toBe("rate_limited");
  });
});

describe("parseErrorBody malformed entries", () => {
  it("drops detail entries without a string code and message, keeping the valid ones", () => {
    const err = parseErrorBody(500, {
      details: [
        null,
        "x",
        { code: "no_speech" },
        { message: "only message" },
        { code: 1, message: "m" },
        { code: "c", message: 2 },
        { code: "audio_too_long", message: "ok" },
      ],
    });
    expect(err.details).toEqual([{ code: "audio_too_long", message: "ok" }]);
    expect(err.code).toBe("audio_too_long");
  });

  it("ignores non-array details and a non-string request_id", () => {
    const err = parseErrorBody(500, { details: "nope", request_id: 123 });
    expect(err.details).toEqual([]);
    expect(err.requestId).toBeUndefined();
    expect(err.code).toBe("unknown");
    expect(parseErrorBody(500, { request_id: "r1" }).requestId).toBe("r1");
  });

  it("treats null and primitive bodies as contract-less", () => {
    for (const b of [null, undefined, 5, "x"]) expect(parseErrorBody(500, b).code).toBe("unknown");
  });
});

describe("describeError", () => {
  it("describes an ApiError with its reference", () => {
    const d = describeError(parseErrorBody(409, body(409, "invalid_state")));
    expect(d).toEqual({
      code: "invalid_state",
      message: messageFor("invalid_state"),
      requestId: "req_123",
    });
  });

  it("describes any other thrown value generically", () => {
    expect(describeError(new TypeError("Failed to fetch"))).toEqual({
      code: "unknown",
      message: GENERIC_MESSAGE,
      requestId: undefined,
    });
  });
});

describe("enum parity with the public schema", () => {
  const item = schema.properties.details.items.properties;

  it("includes the cap codes", () => {
    for (const code of ["monthly_cap_reached", "interview_cap_reached", "email_unverified"]) {
      expect(item.code.enum).toContain(code);
    }
  });

  it("schema period is month only", () => {
    expect(item.period.enum).toEqual(["month"]);
  });
});

describe("isNotFoundError / describeLookupError", () => {
  it("treats 404 and 422 invalid_parameters (malformed id) as not found, nothing else", () => {
    const e = (status: number, code: string) => parseErrorBody(status, body(status, code));
    expect(isNotFoundError(e(404, "not_found"))).toBe(true);
    expect(isNotFoundError(e(422, "invalid_parameters"))).toBe(true);
    expect(isNotFoundError(e(422, "rating_invalid"))).toBe(false);
    expect(isNotFoundError(e(500, "internal_error"))).toBe(false);
    expect(describeLookupError(e(422, "invalid_parameters")).code).toBe("not_found");
    expect(describeLookupError(e(500, "internal_error")).code).toBe("internal_error");
  });
});

describe("failureView", () => {
  const doc = (o: Record<string, unknown>) => ({ error_code: null, ...o }) as Parameters<typeof failureView>[0];
  const NOT = "This did not count toward your limit.";
  const YES = "This counted toward your limit.";

  it("transient: code message, new-session action", () => {
    const v = failureView(doc({ error_code: "upstream_unavailable", error_kind: "transient", counted: false }));
    expect(v).toEqual({ action: "new_session", message: messageFor("upstream_unavailable"), note: NOT });
  });

  it("permanent_internal: our-side copy, new session", () => {
    const v = failureView(doc({ error_code: "internal_error", error_kind: "permanent_internal", counted: false }));
    expect(v).toEqual({
      action: "new_session",
      message: "Something went wrong on our side. Please start a new session.",
      note: NOT,
    });
  });

  it("user_file: per-code text and upload action", () => {
    const base = { error_code: "no_speech", error_kind: "user_file" };
    expect(failureView(doc({ ...base, counted: false }))).toEqual({
      action: "upload_different",
      message: messageFor("no_speech"),
      note: NOT,
    });
    expect(failureView(doc({ ...base, counted: true })).note).toBe(YES);
  });

  it("unknown code and no kind falls back to permanent_internal copy", () => {
    for (const d of [doc({ error_code: "something_new" }), doc({}), doc({ error_code: "toString" })]) {
      const v = failureView(d);
      expect(v.action).toBe("new_session");
      expect(v.message).toMatch(/on our side/);
    }
  });

  it.each(["transient", "user_file", "permanent_internal", null, "future_kind"])(
    "the note follows counted alone for error_kind=%s",
    (kind) => {
      expect(failureView(doc({ error_kind: kind, error_code: "run_failed", counted: true })).note).toBe(YES);
      expect(failureView(doc({ error_kind: kind, error_code: "run_failed", counted: false })).note).toBe(NOT);
      expect(failureView(doc({ error_kind: kind, error_code: "run_failed", counted: null })).note).toBeUndefined();
      expect(failureView(doc({ error_kind: kind, error_code: "run_failed" })).note).toBeUndefined();
    },
  );
});

describe("cancelErrorMessage", () => {
  it("409 reads as already finished; anything else as a retryable failure", () => {
    expect(cancelErrorMessage(parseErrorBody(409, "invalid_state"))).toBe("This session already finished or failed.");
    expect(cancelErrorMessage(parseErrorBody(500, "internal_error"))).toBe("We couldn't cancel this session. Try again.");
    expect(cancelErrorMessage(new TypeError("network"))).toBe("We couldn't cancel this session. Try again.");
  });
});

describe("essential page query failures", () => {
  it("escalates initial network/server errors and preserves API error statuses", () => {
    const empty = { state: { data: undefined } };
    expect(pageLoadError(new TypeError("Failed to fetch"), empty)).toBe(true);
    for (const status of [500, 502, 503, 504]) {
      const error = new ApiError(status, "internal_error", []);
      expect(pageLoadError(error, empty)).toBe(true);
      expect(error.status).toBe(status);
    }
  });
  it("keeps validation, auth, not found, limits and background failures local", () => {
    for (const status of [400, 401, 403, 404, 409, 422, 429]) {
      expect(pageLoadError(new ApiError(status, "unknown", []), { state: { data: undefined } })).toBe(false);
    }
    expect(pageLoadError(new ApiError(503, "internal_error", []), { state: { data: { items: [] } } })).toBe(false);
    expect(pageLoadError(new TypeError("Failed to fetch"), { state: { data: [] } })).toBe(false);
  });
});
