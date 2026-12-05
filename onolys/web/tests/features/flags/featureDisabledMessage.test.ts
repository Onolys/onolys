import { describe, expect, it } from "vitest";
import { ApiError, describeError, messageForCode, parseErrorBody } from "@/api/errors";

const MESSAGE = "This feature isn't available for your account right now.";

describe("feature_disabled message", () => {
  it("has its own plain message that reads sensibly alone", () => {
    expect(messageForCode("feature_disabled")).toBe(MESSAGE);
  });

  it("is what a 403 feature_disabled response shows", () => {
    const err = parseErrorBody(403, { details: [{ code: "feature_disabled", message: "x" }], request_id: "req_1" });
    expect(err).toBeInstanceOf(ApiError);
    expect(err.userMessage).toBe(MESSAGE);
    expect(describeError(err)).toMatchObject({ code: "feature_disabled", message: MESSAGE });
  });
});
