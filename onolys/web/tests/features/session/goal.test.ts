import { describe, expect, it } from "vitest";
import { ApiError } from "@/api/errors";
import { goalCard, goalFromCard, goalIssue, goalIssueFromApi } from "@/features/session/goal";

const detail = (issue: string) => ({ code: "rating_invalid" as const, issue: issue as never, message: "The rating card is not valid." });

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
    expect(goalIssueFromApi(new ApiError(422, "rating_invalid", [detail("too_long")]))).toBe("Shorten the change goal and try again.");
    expect(goalIssueFromApi(new ApiError(422, "rating_invalid", [detail("required")]))).toMatch(/required/i);
    expect(goalIssueFromApi(new ApiError(422, "rating_invalid", [detail("invalid")]))).toBe("Check this field.");
  });

  it("returns nothing for details without an issue", () => {
    expect(goalIssueFromApi(new ApiError(422, "rating_invalid", [{ code: "rating_invalid", message: "The rating card is not valid." }]))).toBeUndefined();
  });
});
