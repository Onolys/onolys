import { describe, expect, it } from "vitest";
import { ApiError } from "@/api/errors";
import { codedSpanBody, codedSpanIssue, codedSpanIssueFromApi, parseClock } from "@/features/upload/codedSpan";
import { uploadLimits } from "tests/helpers/api";

const limits = uploadLimits({ coded_max_duration_s: 25 * 60 });

describe("coded span", () => {
  it("parses mm:ss and rejects anything else", () => {
    expect(parseClock("05:30")).toBe(330_000);
    expect(parseClock(" 5:30 ")).toBe(330_000);
    expect(parseClock("90:00")).toBe(5_400_000);
    for (const bad of ["", "5", "5:7", "5:60", "-1:00", "1:2:3", "ab:cd"]) expect(parseClock(bad)).toBeUndefined();
  });

  it("is blank (whole session) with no body, and sends milliseconds otherwise", () => {
    expect(codedSpanIssue("", "  ", limits)).toBeUndefined();
    expect(codedSpanBody("", "")).toBeUndefined();
    expect(codedSpanBody("00:00", "10:00")).toEqual({ start_ms: 0, end_ms: 600_000 });
  });

  it("blocks half-filled, malformed, inverted, empty and over-limit spans", () => {
    expect(codedSpanIssue("01:00", "", limits)).toMatch(/both/i);
    expect(codedSpanIssue("", "01:00", limits)).toMatch(/both/i);
    expect(codedSpanIssue("1", "2:00", limits)).toMatch(/minutes and seconds/i);
    expect(codedSpanIssue("05:00", "05:00", limits)).toMatch(/end must be after/i);
    expect(codedSpanIssue("06:00", "05:00", limits)).toMatch(/end must be after/i);
    expect(codedSpanIssue("00:00", "25:01", limits)).toMatch(/at most 25 minutes/i);
    expect(codedSpanIssue("10:00", "35:00", limits)).toBeUndefined(); // exactly 25 minutes: half-open range
    expect(codedSpanBody("06:00", "05:00")).toBeUndefined();
  });

  it("maps invalid_coded_span to fixed copy", () => {
    const err = new ApiError(422, "invalid_coded_span", [{ code: "invalid_coded_span", message: "private text" }]);
    expect(codedSpanIssueFromApi(err)).toMatch(/coded span/i);
    expect(codedSpanIssueFromApi(err)).not.toMatch(/private/);
    expect(codedSpanIssueFromApi(new ApiError(422, "rating_invalid", []))).toBeUndefined();
  });
});
