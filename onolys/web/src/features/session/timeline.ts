/**
 * Session timeline derived from the session state and input flags.
 */
import { ApiErrorCode, failsTranscription } from "../../api/errorCodes";
import type { SessionStatusDoc } from "../../api/statusListener";
import { DETECT_CLINICIAN_STEP } from "../../constants";
import { isUploadState } from "./progress";

export type StepKey = "upload" | "transcribe" | "detect" | "run" | "report";
export type StepStatus = "done" | "current" | "pending" | "failed";

export interface TimelineStep {
  key: StepKey;
  label: string;
  status: StepStatus;
  subLabel?: string;
}

export interface Timeline {
  steps: TimelineStep[];
  /** One or more plain lines for the `aria-live` status text. */
  lines: string[];
  /** One-line leave/stay hint for the phase; null in terminal states. */
  hint: string | null;
}

export type TimelineInput = Pick<
  SessionStatusDoc,
  "state" | "step" | "error_code" | "transcript_ready"
>;

const LABELS: Record<StepKey, string> = {
  upload: "Upload",
  transcribe: "Transcribe",
  detect: "Identify clinician",
  run: "Onolys scoring",
  report: "Report",
};
const ORDER = Object.keys(LABELS) as StepKey[];

const RUN_SUBLABELS: Record<string, string> = {
  code: "Coding the session",
  tips: "Writing tips",
  assemble: "Building the report",
};
const DEFAULT_SUBLABEL = RUN_SUBLABELS.code;

/** Which step a `failed` session stopped at, from the error code and what had finished. */
function failedAt(doc: TimelineInput): StepKey {
  if (doc.step === DETECT_CLINICIAN_STEP || doc.error_code === ApiErrorCode.CLINICIAN_DETECTION_FAILED) return "detect";
  if (failsTranscription(doc.error_code)) return "transcribe";
  return doc.transcript_ready ? "run" : "transcribe";
}

const HINT_UPLOAD = "Keep this tab open until upload finishes";

/** Translate session state and completed inputs into step statuses, including where a run failed. */
export function deriveTimeline(doc: TimelineInput): Timeline {
  const { state } = doc;
  const failedStep = state === "failed" ? failedAt(doc) : null;
  const uploadPhase = isUploadState(state);
  const allPending = state === "deleting" || state === "cancelled" || state === "upload_failed";

  const status: Record<StepKey, StepStatus> = {
    upload: "pending",
    transcribe: "pending",
    detect: "pending",
    run: "pending",
    report: "pending",
  };

  if (!allPending) {
    // Upload / Transcribe (validating folds into it) follow the pipeline state.
    status.upload = uploadPhase ? "current" : "done";
    if (!uploadPhase) {
      status.transcribe = state === "transcribing" || state === "validating" ? "current" : "done";
    }
    if (state === "failed") {
      if (failedStep === "transcribe") status.transcribe = "failed";
      if (failedStep === "detect") status.detect = "failed";
      if (failedStep === "run") {
        status.detect = "done";
        status.run = "failed";
      }
    }

    if (state === "detecting") status.detect = "current";
    if (state === "running") {
      status.detect = "done";
      status.run = "current";
    }
    if (state === "report_ready") {
      status.detect = "done";
      status.run = "done";
      status.report = "done";
    }
  }

  const steps: TimelineStep[] = ORDER.map((key) => ({
    key,
    label: LABELS[key],
    status: status[key],
  }));
  if (state === "validating") steps.find((s) => s.key === "transcribe")!.subLabel = "Checking audio";
  const runStep = steps.find((s) => s.key === "run")!;
  const runLabel = state === "running" ? (RUN_SUBLABELS[doc.step ?? ""] ?? DEFAULT_SUBLABEL) : undefined;
  if (runLabel) runStep.subLabel = runLabel;

  let lines: string[];
  switch (state) {
    case "created":
      lines = ["Getting ready to upload your recording."];
      break;
    case "uploading":
      lines = ["Uploading your recording."];
      break;
    case "upload_incomplete":
      lines = ["Your upload didn't finish. Pick the file again to resume, or delete this session."];
      break;
    case "validating":
      lines = ["Checking your audio."];
      break;
    case "transcribing":
      lines = ["Transcribing the recording."];
      break;
    case "detecting":
      lines = ["Identifying the clinician."];
      break;
    case "running":
      lines = [runLabel!];
      break;
    case "report_ready":
      lines = ["Your report is ready."];
      break;
    case "failed":
    case "upload_failed": // SessionPage shows its own view; this keeps the switch exhaustive
      lines = ["This session couldn't be completed."];
      break;
    case "cancelled": // SessionPage shows CancelledView before the timeline
      lines = ["This session was cancelled."];
      break;
    case "deleting":
      lines = ["Deleting this session."];
      break;
    default: {
      // A new SessionState must be handled above: this fails typecheck until it is.
      const unhandled: never = state;
      lines = [String(unhandled)];
    }
  }

  return { steps, lines, hint: uploadPhase ? HINT_UPLOAD : null };
}
