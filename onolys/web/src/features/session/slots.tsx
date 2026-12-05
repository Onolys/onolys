/**
 * Mount points: the change-goal recovery form (`features/rating`). The
 * uploader lives in `features/upload`.
 */
import type { SessionStatusDoc } from "../../api/statusListener";
import { SetupFallback } from "./SetupFallback";
export { UploadSlot } from "../upload/UploadSlot";

export interface SlotProps {
  sessionId: string;
  doc: SessionStatusDoc;
}

/** Goal recovery: only an unsubmitted, live session whose interview could not save the goal shows the form. */
export function GoalSlot({ sessionId, doc }: SlotProps) {
  const locked = doc.rating_submitted || doc.state === "running" || doc.state === "failed" || doc.state === "report_ready";
  if (locked || doc.state === "deleting") return null;
  return (
    <div data-slot="rating-fallback" data-session={sessionId}>
      <SetupFallback sessionId={sessionId} />
    </div>
  );
}
