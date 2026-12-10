/**
 * Session-page recovery: an interview session whose change-goal save failed sets it here. Same field as the upload screen; the
 * "Continue" button only does the final no-rating `PUT /rating` (409 `rating_final` = done).
 */
import { Button, ErrorNote } from "@ds";
import { useEffect, useState } from "react";
import { unwrap } from "../../api/client";
import { ApiError, describeError } from "../../api/errors";
import { ApiErrorCode, hasErrorCode } from "../../api/errorCodes";
import { useApiClient } from "../../api/useApiClient";
import { reasonForError, track } from "../../app/analytics";
import { goalFromCard, goalIssue, goalIssueFromApi } from "./goal";
import { saveGoal, SetupFields } from "./SetupFields";

/** Recover an unsaved interview change goal by prefilling the last available card and letting the user submit it. */
export function SetupFallback({ sessionId }: { sessionId: string }) {
  const client = useApiClient();
  const [goal, setGoal] = useState("");
  const [issue, setIssue] = useState<string | undefined>();
  const [prefillFailed, setPrefillFailed] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Prefill from the draft (or last final) once; never overwrite what the user already typed.
  useEffect(() => {
    let live = true;
    void (async () => {
      try {
        const data = unwrap(await client.GET("/sessions/{id}/rating", { params: { path: { id: sessionId } } }));
        if (!live) return;
        setPrefillFailed(false);
        const g = goalFromCard(data.draft?.card ?? data.final?.card);
        if (g) setGoal((cur) => (cur === "" ? g : cur));
      } catch {
        if (live) setPrefillFailed(true);
      }
    })();
    return () => {
      live = false;
    };
  }, [client, sessionId]);

  const onContinue = async (e: { preventDefault: () => void }) => {
    e.preventDefault();
    if (busy) return;
    setError(null);
    const local = goalIssue(goal);
    if (local) {
      setIssue(local);
      return;
    }
    setIssue(undefined);
    setBusy(true);
    try {
      await saveGoal(client, sessionId, goal);
      track("goal_save", { outcome: "success" });
    } catch (err) {
      track("goal_save", { outcome: "error", reason: reasonForError(err) });
      if (err instanceof ApiError && hasErrorCode(err, ApiErrorCode.RATING_INVALID)) setIssue(goalIssueFromApi(err) ?? "Check this field.");
      else setError(describeError(err).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="grid gap-3" onSubmit={(e) => void onContinue(e)} noValidate>
      {prefillFailed ? <ErrorNote role="alert">We couldn't load the saved change goal. Enter it below to continue.</ErrorNote> : null}
      <SetupFields goal={goal} onGoal={(v) => setGoal(v)} issue={issue} />
      {error ? <ErrorNote role="alert">{error}</ErrorNote> : null}
      <div>
        <Button type="submit" disabled={busy}>
          Continue
        </Button>
      </div>
    </form>
  );
}
