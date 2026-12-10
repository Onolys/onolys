/** Upload progress, cancel, "Retry upload" and "Resume upload" on the session page. */
import { Button, Input, NOTE, Field, ErrorNote, Notice } from "@ds";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useSyncExternalStore } from "react";
import { describeError } from "../../api/errors";
import { ApiErrorCode, isUploadLimitError, messageFor } from "../../api/errorCodes";
import type { SessionStatusDoc } from "../../api/statusListener";
import { useApiClient } from "../../api/useApiClient";
import { useUploadLimits } from "../../api/useUploadLimits";
import { audioAccept } from "../../api/uploadLimits";
import type { UploadLimits } from "../../api/types";
import { ErrorCard } from "../../api/ErrorCard";
import { reasonForError, track } from "../../app/analytics";
import { USAGE_KEY, useUsage } from "../usage/useUsage";
import { formatResetDate } from "../usage/usage";
import { FileNotices } from "./FileNotices";
import { prepareUpload } from "./startUpload";
import { getJob, subscribeRegistry, type UploadJob } from "./uploader";
import { useFilePick } from "./useFilePick";

const NO_STATE = { phase: "idle", loaded: 0, total: 0, attempt: 0 } as const;
const /** Show an upload byte count in binary megabytes to one decimal place. */ mb = (n: number) => (n / (1024 * 1024)).toFixed(1);

/** Watch the shared registry so this route can reconnect to an upload already running in the tab. */
function useJob(sessionId: string): UploadJob | undefined {
  return useSyncExternalStore(subscribeRegistry, () => getJob(sessionId));
}

/** Record a user-started upload retry once its run ends; a cancelled or replaced run has no outcome. */
async function retryUpload(job: UploadJob | undefined): Promise<void> {
  if (!job || job.active) return;
  await job.retry();
  const state = job.getState();
  if (state?.phase === "done") track("upload_retry", { outcome: "success" });
  else if (state?.phase === "failed") track("upload_retry", { outcome: "error", reason: reasonForError(state.error?.code) });
}

/** Never-uploaded session: pick the file again, get a fresh URL, upload, complete. */
function ResumeUpload({ sessionId, limits }: { sessionId: string; limits?: UploadLimits }) {
  const client = useApiClient();
  const queryClient = useQueryClient();
  const filePick = useFilePick(limits);
  const busy = useRef(false); // sync guard: a double-click must not request two URLs
  const resume = useMutation({
    mutationFn: async (f: File) => {
      await prepareUpload(client, sessionId, f, {
        onCompleteSettled: () => void queryClient.invalidateQueries({ queryKey: USAGE_KEY }),
      });
      void retryUpload(getJob(sessionId));
    },
    onError: (error) => {
      track("upload_retry", { outcome: "error", reason: reasonForError(error) });
      busy.current = false;
    },
  });
  const err = resume.error ? describeError(resume.error, { limits }) : null;
  return (
    <div className="grid gap-3">
      <Field label="Audio recording">
        {(id) => (
          <Input
            id={id}
            type="file"
            accept={audioAccept(limits)}
            onChange={(e) => void filePick.pick(e.target.files?.[0])}
          />
        )}
      </Field>
      <FileNotices pick={filePick} />
      {err ? <ErrorCard code={err.code} message={err.message} reference={err.requestId} /> : null}
      <Button
        type="button"
        className="justify-self-start"
        disabled={!filePick.ready || resume.isPending}
        onClick={() => {
          if (!filePick.file || busy.current) return;
          busy.current = true;
          resume.mutate(filePick.file);
        }}
      >
        {resume.isPending ? "Resuming…" : "Resume upload"}
      </Button>
    </div>
  );
}

/**
 * `onFraction` reports this tab's real byte fraction (0-1) for the overall progress bar,
 * or null when there is no counter (a reload, no job). This component draws no overall bar itself.
 */
export function UploadSlot({
  sessionId,
  doc,
  onFraction,
}: {
  sessionId: string;
  doc: SessionStatusDoc;
  onFraction?: (fraction: number | null) => void;
}) {
  const job = useJob(sessionId);
  // Stable per job: a new function each render would unsubscribe and resubscribe (and evict a finished job).
  const subscribe = useCallback((fn: () => void) => (job ? job.subscribe(fn) : () => undefined), [job]);
  const state = useSyncExternalStore(subscribe, () => (job ? job.getState() : NO_STATE));
  const running = job !== undefined && (state.phase === "uploading" || state.phase === "completing");
  const needsResume = !running && (doc.state === "upload_incomplete" || !job);
  const missingGoal = !doc.rating_submitted && !running;
  const error = state.phase === "failed" ? state.error : undefined;
  const limits = useUploadLimits((needsResume && !missingGoal) || isUploadLimitError(error?.code));
  const capError = error?.code === ApiErrorCode.MONTHLY_CAP_REACHED;
  const { data: usage } = useUsage(capError);

  const fraction = job && state.total > 0 ? Math.min(1, state.loaded / state.total) : null;
  useEffect(() => {
    onFraction?.(fraction);
  }, [fraction, onFraction]);

  if (missingGoal) {
    return (
      <ErrorCard
        code={ApiErrorCode.CHANGE_GOAL_REQUIRED}
        message="This session has no saved change goal. Start a new session to upload the recording."
      />
    );
  }

  // No upload running in this tab (stale server state, a reload, a second tab): pick the file again.
  if (needsResume) {
    return (
      <div data-slot="upload" data-session={sessionId} className="grid gap-3">
        <Notice>
          {doc.state === "upload_incomplete"
            ? "Pick the same recording again to resume the upload."
            : "This upload isn't running in this tab. Pick the same recording again to continue it."}
        </Notice>
        <ResumeUpload sessionId={sessionId} limits={limits} />
      </div>
    );
  }
  if (!job) return null;

  const pct = state.total > 0 ? Math.min(100, Math.round((state.loaded / state.total) * 100)) : 0;
  const failureMessage = capError || (limits && isUploadLimitError(error?.code))
    ? messageFor(error?.code, { limits, resetsAt: formatResetDate(usage?.eval.month.resets_at) })
    : (error?.message ?? "The upload didn't finish.");
  return (
    <div data-slot="upload" data-session={sessionId} className="grid gap-3">
      {state.phase === "uploading" || state.phase === "completing" ? (
        <>
          <p>
            {mb(state.loaded)} of{" "}
            {mb(state.total)} MB ({pct}%)
          </p>
          {state.attempt > 0 ? <p className={NOTE}>Trying again…</p> : null}
          {state.phase === "uploading" ? (
            <Button
              type="button"
              variant="outline"
              className="justify-self-start"
              onClick={() => {
                job.cancel();
                track("upload_cancel", { outcome: "success" });
              }}
            >
              Cancel upload
            </Button>
          ) : null}
        </>
      ) : null}
      {state.phase === "done" ? <p className={NOTE}>Upload finished.</p> : null}
      {state.phase === "failed" || state.phase === "cancelled" ? (
        <>
          <ErrorNote role="alert">{state.phase === "cancelled" ? "Upload cancelled." : failureMessage}</ErrorNote>
          <Button type="button" className="justify-self-start" onClick={() => void retryUpload(job)}>
            Retry upload
          </Button>
        </>
      ) : null}
    </div>
  );
}
