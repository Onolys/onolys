import { describe, expect, it } from "vitest";
import { ApiError } from "@/api/errors";
import { goalCard, goalFromCard, goalIssue, goalIssueFromApi, softCount } from "@/features/rating/goal";

const detail = (field: string, issue: string) => ({ code: "rating_invalid" as const, field, issue: issue as never, message: `${field}: ${issue}` });

describe("softCount", () => {
  it("warns past the limit, counting code points, and never blocks", () => {
    expect(softCount("abc", 1000)).toEqual({ length: 3, limit: 1000, over: false });
    expect(softCount("x".repeat(1001), 1000)).toMatchObject({ length: 1001, over: true });
    expect(softCount("😀".repeat(1000), 1000)).toMatchObject({ length: 1000, over: false });
  });
});

describe("goal card", () => {
  it("carries only the change goal and reads it back", () => {
    expect(goalCard("Cut down")).toEqual({ change_goal: "Cut down" });
    expect(goalFromCard(goalCard("Cut down"))).toBe("Cut down");
    expect(goalFromCard(undefined)).toBe("");
    expect(goalFromCard({ change_goal: null })).toBe("");
  });

  it("blocks a blank goal locally", () => {
    expect(goalIssue("   ")).toMatch(/required/i);
    expect(goalIssue("Cut down")).toBeUndefined();
  });
});

describe("goalIssueFromApi", () => {
  it("maps the change_goal detail to a local message without echoing server text", () => {
    expect(goalIssueFromApi(new ApiError(422, "rating_invalid", [detail("change_goal", "too_long")]))).toMatch(/1,000/);
    expect(goalIssueFromApi(new ApiError(422, "rating_invalid", [detail("change_goal", "required")]))).toMatch(/required/i);
    expect(goalIssueFromApi(new ApiError(422, "rating_invalid", [detail("change_goal", "invalid")]))).toBe("Check this field.");
  });

  it("returns nothing for details that do not name the goal", () => {
    expect(goalIssueFromApi(new ApiError(422, "rating_invalid", [detail("notes", "too_long"), detail("$", "too_large")]))).toBeUndefined();
    expect(goalIssueFromApi(new ApiError(422, "rating_invalid", [{ code: "rating_invalid", message: "The rating card is not valid." }]))).toBeUndefined();
  });
});
