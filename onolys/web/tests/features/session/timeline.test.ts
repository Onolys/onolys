import { describe, expect, it } from "vitest";
import { deriveTimeline, type TimelineInput } from "@/features/session/timeline";

type SessionState = TimelineInput["state"];

const STATES: SessionState[] = [
  "created",
  "uploading",
  "upload_incomplete",
  "upload_failed",
  "validating",
  "transcribing",
  "detecting",
  "running",
  "report_ready",
  "failed",
  "cancelled",
  "deleting",
];

interface Flags {
  transcript_ready: boolean;
}
const none: Flags = { transcript_ready: false };
const T = { transcript_ready: true };

// Steps: upload, transcribe, detect, run, report.
// d = done, c = current, p = pending, f = failed.
type Row = [
  name: string,
  state: SessionState,
  flags: Partial<Flags>,
  extra: { step?: string | null; error_code?: string | null },
  statuses: string,
  lines: string[],
];

const ROWS: Row[] = [
  ["created", "created", {}, {}, "cpppp", ["Getting ready to upload your recording."]],
  ["uploading", "uploading", {}, {}, "cpppp", ["Uploading your recording."]],
  ["validating", "validating", {}, {}, "dcppp", ["Checking your audio."]],
  ["transcribing", "transcribing", {}, {}, "dcppp", ["Transcribing the recording."]],
  ["detecting the clinician", "detecting", T, {}, "ddcpp", ["Identifying the clinician."]],
  ["running, code", "running", T, { step: "code" }, "dddcp", ["Coding the session"]],
  ["running, tips", "running", T, { step: "tips" }, "dddcp", ["Writing tips"]],
  ["running, assemble", "running", T, { step: "assemble" }, "dddcp", ["Building the report"]],
  ["running, no step yet", "running", T, { step: null }, "dddcp", ["Coding the session"]],
  ["running, unknown step", "running", T, { step: "zzz" }, "dddcp", ["Coding the session"]],
  ["report_ready", "report_ready", T, {}, "ddddd", ["Your report is ready."]],
  [
    "failed at clinician detection",
    "failed",
    {},
    { error_code: "clinician_detection_failed" },
    "ddfpp",
    ["This session couldn't be completed."],
  ],
  [
    "provider failure during clinician detection",
    "failed",
    T,
    { error_code: "upstream_unavailable", step: "detect-clinician" },
    "ddfpp",
    ["This session couldn't be completed."],
  ],
  [
    "failed at transcribe",
    "failed",
    {},
    { error_code: "no_speech" },
    "dfppp",
    ["This session couldn't be completed."],
  ],
  [
    "failed at transcribe (speakers_not_separated)",
    "failed",
    {},
    { error_code: "speakers_not_separated" },
    "dfppp",
    ["This session couldn't be completed."],
  ],
  [
    "failed during run",
    "failed",
    T,
    { error_code: "internal_error", step: null },
    "dddfp",
    ["This session couldn't be completed."],
  ],
  ["deleting", "deleting", T, {}, "ppppp", ["Deleting this session."]],
  ["upload_incomplete", "upload_incomplete", {}, {}, "cpppp", ["Your upload didn't finish. Pick the file again to resume, or delete this session."]],
  ["cancelled", "cancelled", T, {}, "ppppp", ["This session was cancelled."]],
  ["upload_failed", "upload_failed", {}, {}, "ppppp", ["This session couldn't be completed."]],
];

const KEYS = ["upload", "transcribe", "detect", "run", "report"];
const LABELS = ["Upload", "Transcribe", "Identify clinician", "Onolys scoring", "Report"];
const doc = (state: SessionState, flags: Partial<Flags>, extra: { step?: string | null; error_code?: string | null }) => ({
  state,
  step: extra.step ?? null,
  error_code: extra.error_code ?? null,
  ...none,
  ...flags,
});

describe("deriveTimeline: table", () => {
  it.each(ROWS)("%s", (_name, state, flags, extra, statuses, lines) => {
    const t = deriveTimeline(doc(state, flags, extra));
    expect(t.steps.map((s) => s.key)).toEqual(KEYS);
    expect(t.steps.map((s) => s.label)).toEqual(LABELS);
    expect(t.steps.map((s) => s.status[0]).join("")).toBe(statuses);
    expect(t.lines).toEqual(lines);
  });
});

describe("deriveTimeline: sub-labels", () => {
  it.each([
    ["validating", "transcribe", "Checking audio"],
    ["transcribing", "transcribe", undefined],
    ["running", "run", "Coding the session"],
    ["detecting", "transcribe", undefined],
    ["failed", "transcribe", undefined],
  ] as const)("%s puts %j sub-label on %s only", (state, key, sub) => {
    const t = deriveTimeline(doc(state, { ...T }, {}));
    expect(t.steps.find((s) => s.key === key)?.subLabel).toBe(sub);
    expect(t.steps.filter((s) => s.subLabel)).toHaveLength(sub ? 1 : 0);
  });
});

describe("deriveTimeline: hint", () => {
  const UPLOAD = "Keep this tab open until upload finishes";
  const HINTS: [SessionState, string | null][] = [
    ["created", UPLOAD],
    ["uploading", UPLOAD],
    ["upload_incomplete", UPLOAD],
    ["validating", null],
    ["transcribing", null],
    ["running", null],
    ["detecting", null],
    ["report_ready", null],
    ["failed", null],
    ["cancelled", null],
    ["upload_failed", null],
    ["deleting", null],
  ];
  it.each(HINTS)("%s -> %j", (state, hint) => {
    expect(deriveTimeline(doc(state, T, {})).hint).toBe(hint);
  });
  it("covers every state", () => {
    expect(HINTS.map(([s]) => s).sort()).toEqual([...STATES].sort());
  });
});

describe("deriveTimeline: every state and transcript readiness combination", () => {
  const combos = STATES.flatMap((state) =>
    [false, true].map((transcript_ready) => ({ state, transcript_ready })),
  );

  it.each(combos)("%o has coherent steps and copy", (doc) => {
    const t = deriveTimeline({ ...doc, step: null, error_code: null });
    expect(t.steps).toHaveLength(5);
    expect(t.lines.length).toBeGreaterThan(0);
    expect(t.lines.every((line) => line.trim().length > 0)).toBe(true);
    const byKey = Object.fromEntries(t.steps.map((step) => [step.key, step.status]));
    const terminalPending = ["deleting", "cancelled", "upload_failed"].includes(doc.state);
    if (terminalPending) expect(t.steps.every((step) => step.status === "pending")).toBe(true);
    expect(byKey.report).toBe(doc.state === "report_ready" ? "done" : "pending");
    expect(t.steps.filter((step) => step.status === "failed")).toHaveLength(doc.state === "failed" ? 1 : 0);
  });
});

describe("deriveTimeline: extras", () => {
  const base = { state: "running" as const, step: "tips", error_code: null, ...none, ...T };

  it("puts the sub-label from step on the running step only", () => {
    const t = deriveTimeline(base);
    expect(t.steps.find((s) => s.key === "run")?.subLabel).toBe("Writing tips");
    expect(t.steps.filter((s) => s.subLabel)).toHaveLength(1);
  });
});
