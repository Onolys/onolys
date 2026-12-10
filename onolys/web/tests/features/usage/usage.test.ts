import { describe, expect, it } from "vitest";
import { blockingPeriod, formatBlockingReset, formatResetDate, remaining, usageLeftText, type Period, type Usage } from "@/features/usage/usage";

const p = (used: number, cap: number): Period => ({ used, cap, resets_at: "2026-12-01T00:00:00.000Z" });
const usage = (e: Period, i: Period = p(0, 5)): Usage => ({ eval: { month: e }, interview: { month: i } });

describe("remaining", () => {
  it("is cap minus used", () => expect(remaining(p(2, 5))).toBe(3));
  it("clamps at 0 when over the cap", () => expect(remaining(p(7, 5))).toBe(0));
  it("is 0 for a zero cap", () => expect(remaining(p(0, 0))).toBe(0));
});

describe("blockingPeriod", () => {
  it("is null while usage is loading", () => expect(blockingPeriod(undefined, "eval")).toBeNull());
  it("is null when both periods have room", () => expect(blockingPeriod(usage(p(1, 10)), "eval")).toBeNull());
  it("is the month period when it is exhausted", () => {
    expect(blockingPeriod(usage(p(10, 10)), "eval")?.period.used).toBe(10);
  });
  it("blocks at 0 left from a zero cap", () => expect(blockingPeriod(usage(p(0, 0)), "eval")).not.toBeNull());
  it("reads the requested kind only", () => {
    const u = usage(p(10, 10), p(0, 5));
    expect(blockingPeriod(u, "interview")).toBeNull();
    expect(blockingPeriod(u, "eval")).not.toBeNull();
  });
});

describe("usageLeftText", () => {
  it("reads 'N of M left this month'", () => expect(usageLeftText(p(2, 5))).toBe("3 of 5 left this month"));
  it("clamps at 0", () => expect(usageLeftText(p(9, 5))).toBe("0 of 5 left this month"));
});

describe("formatBlockingReset", () => {
  it("is undefined with no blocking period", () => expect(formatBlockingReset(null)).toBeUndefined());
  it("uses the UTC date for a reset at midnight UTC", () => {
    expect(formatBlockingReset({ period: p(1, 1) })).toBe("Dec 1, 2026 (UTC)");
  });
  it("omits an unavailable reset date", () => {
    expect(formatResetDate(undefined)).toBeUndefined();
    expect(formatResetDate("invalid")).toBeUndefined();
  });
});
