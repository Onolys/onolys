/** The required "Change goal" field, shared by the upload screen and the session-page recovery form. */
import { Label, Textarea } from "@ds";
import { useId } from "react";
import { unwrap } from "@/api/client";
import { ApiErrorCode, hasErrorCode } from "@/api/errorCodes";
import type { ApiClient } from "@/api/client";
import { goalCard } from "./goal";

/**
 * Save the goal as the final no-rating card. 409 `rating_final` (already final) counts as done;
 * every other error (e.g. 422 `rating_invalid`) is rethrown for the caller.
 */
export async function saveGoal(client: ApiClient, sessionId: string, goal: string): Promise<void> {
  try {
    unwrap(
      await client.PUT("/sessions/{id}/rating", {
        params: { path: { id: sessionId } },
        body: { final: true, no_rating: true, card: goalCard(goal) },
      }),
    );
  } catch (e) {
    if (!hasErrorCode(e, ApiErrorCode.RATING_FINAL)) throw e;
  }
}

export interface SetupFieldsProps {
  goal: string;
  onGoal: (v: string) => void;
  /** Locked once the goal is stored for the session. */
  disabled?: boolean;
  /** Field message, e.g. from a 422 `rating_invalid`. */
  issue?: string;
}

/** Connect the required change-goal input to its validation message for assistive technology. */
export function SetupFields({ goal, onGoal, disabled, issue }: SetupFieldsProps) {
  const id = useId();
  return (
    <div className="grid gap-1">
      <Label htmlFor={id} className="min-h-0 text-base font-semibold">
        Change goal
      </Label>
      <Textarea
        id={id}
        required
        rows={2}
        value={goal}
        disabled={disabled}
        aria-invalid={issue ? true : undefined}
        aria-describedby={issue ? "change-goal-issue" : undefined}
        onChange={(e) => onGoal(e.target.value)}
      />
      {issue ? (
        <span id="change-goal-issue" role="alert" className="text-sm text-destructive">
          {issue}
        </span>
      ) : null}
    </div>
  );
}
