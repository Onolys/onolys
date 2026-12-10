/**
 * The change goal: the only field of the stored rating card. Local check, the card sent to the API, and
 * the field message for a 422 `rating_invalid`. The coded span is not part of the card; it is set at session input (`features/upload/codedSpan.ts`).
 */
import { ApiErrorCode } from "@/api/errorCodes";
import type { ApiError } from "@/api/errors";
import type { RatingCard } from "@/api/types";

/** The goal stored in a draft or final card; empty when none. */
export const /** Read the stored change goal so a form can restore it without handling absent cards itself. */ goalFromCard = (card: RatingCard | undefined): string => card?.change_goal ?? "";

export const /** Wrap the change goal in the rating payload expected by the session API. */ goalCard = (goal: string): RatingCard => ({ change_goal: goal });

/** Local blocker for the goal (blank), or undefined when fine. */
export const /** Block empty or whitespace-only change goals before sending the form. */ goalIssue = (goal: string): string | undefined => (goal.trim() === "" ? "Change goal is required." : undefined);

/**
 * Field message from a 422 `rating_invalid` detail. The change goal is the only field of the card the web
 * sends, so the issue alone says what is wrong with it. The message is chosen locally; server text is never
 * shown (no PHI). Undefined when no detail carries an issue.
 */
export function goalIssueFromApi(err: ApiError): string | undefined {
  const d = err.details.find((x) => x.code === ApiErrorCode.RATING_INVALID && x.issue);
  if (!d) return undefined;
  if (d.issue === "too_long") return "Shorten the change goal and try again.";
  if (d.issue === "required") return "Change goal is required.";
  return "Check this field.";
}
