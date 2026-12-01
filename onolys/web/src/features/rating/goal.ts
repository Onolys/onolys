/**
 * The change goal: the only field of the stored rating card. Local check, the card sent to the API, and
 * the field message for a 422 `rating_invalid`. The coded span is never sent (the engine picks it).
 */
import { CHANGE_GOAL_MAX } from "../../constants";
import type { ApiError } from "../../api/errors";
import type { RatingCard } from "../../api/types";

/** Character count by code points, like the API's length check; never blocks typing. */
export function softCount(value: string, limit: number) {
  const length = [...value].length;
  return { length, limit, over: length > limit };
}

/** The goal stored in a draft or final card; empty when none. */
export const goalFromCard = (card: RatingCard | undefined): string => card?.change_goal ?? "";

export const goalCard = (goal: string): RatingCard => ({ change_goal: goal });

/** Local blocker for the goal (blank), or undefined when fine. */
export const goalIssue = (goal: string): string | undefined => (goal.trim() === "" ? "Change goal is required." : undefined);

/**
 * Field message from a 422 `rating_invalid` detail for `change_goal`. The message is chosen locally; server
 * text is never shown (no PHI). Undefined when no detail names the goal.
 */
export function goalIssueFromApi(err: ApiError): string | undefined {
  const d = err.details.find((x) => x.field === "change_goal");
  if (!d) return undefined;
  if (d.issue === "too_long") return `Too long: keep this to ${CHANGE_GOAL_MAX.toLocaleString("en-US")} characters or fewer.`;
  if (d.issue === "required") return "Change goal is required.";
  return "Check this field.";
}
