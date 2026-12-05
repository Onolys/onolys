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
  "awaiting_input",
  "queued",
  "running",
  "report_ready",
  "failed",
  "cancelled",
  "deleting",
];

interface Flags {
  transcript_ready: boolean;
  rating_submitted: boolean;
}
const none: Flags = { transcript_ready: false, rating_submitted: false };
const T = { transcript_ready: true };
const R = { rating_submitted: true };

// Steps: upload, transcribe, run, report.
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
  ["created", "created", {}, {}, "cppp", ["Getting ready to upload your recording."]],
  ["created, goal already filled", "created", R, {}, "cppp", ["Getting ready to upload your recording."]],
  ["uploading", "uploading", {}, {}, "cppp", ["Uploading your recording."]],
  ["validating", "validating", {}, {}, "dcpp", ["Checking your audio."]],
  ["validating, goal filled early", "validating", R, {}, "dcpp", ["Checking your audio."]],
  ["transcribing", "transcribing", {}, {}, "dcpp", ["Transcribing the recording."]],
  ["transcribing, goal filled early", "transcribing", R, {}, "dcpp", ["Transcribing the recording."]],
  ["awaiting_input: goal missing", "awaiting_input", T, {}, "ddpp", ["Waiting for your change goal"]],
  ["awaiting_input: all in, starting", "awaiting_input", { ...T, ...R }, {}, "ddpp", ["Starting the rating."]],
  ["running, code", "running", { ...T, ...R }, { step: "code" }, "ddcp", ["Coding the session"]],
  ["running, tips", "running", { ...T, ...R }, { step: "tips" }, "ddcp", ["Writing tips"]],
  ["running, assemble", "running", { ...T, ...R }, { step: "assemble" }, "ddcp", ["Building the report"]],
  ["running, no step yet", "running", { ...T, ...R }, { step: null }, "ddcp", ["Coding the session"]],
  ["running, unknown step", "running", { ...T, ...R }, { step: "zzz" }, "ddcp", ["Coding the session"]],
  ["report_ready", "report_ready", { ...T, ...R }, {}, "dddd", ["Your report is ready."]],
  [
    "failed, file-check code, pre-transcript",
    "failed",
    {},
    { error_code: "audio_unreadable" },
    "dfpp",
    ["This session couldn't be completed."],
  ],
  [
    "failed at transcribe",
    "failed",
    {},
    { error_code: "no_speech" },
    "dfpp",
    ["This session couldn't be completed."],
  ],
  [
    "failed at transcribe (speakers_not_separated)",
    "failed",
    {},
    { error_code: "speakers_not_separated" },
    "dfpp",
    ["This session couldn't be completed."],
  ],
  [
    "failed during run",
    "failed",
    { ...T, ...R },
    { error_code: "internal_error", step: null },
    "ddfp",
    ["This session couldn't be completed."],
  ],
  [
    "failed during run, goal missing",
    "failed",
    { ...T },
    { error_code: "upstream_unavailable" },
    "ddfp",
    ["This session couldn't be completed."],
  ],
  ["deleting", "deleting", { ...T, ...R }, {}, "pppp", ["Deleting this session."]],
  ["upload_incomplete", "upload_incomplete", {}, {}, "cppp", ["Your upload didn't finish. Pick the file again to resume, or delete this session."]],
  ["cancelled", "cancelled", { ...T, ...R }, {}, "pppp", ["This session was cancelled."]],
  ["upload_failed", "upload_failed", {}, {}, "pppp", ["This session couldn't be completed."]],
];

const KEYS = ["upload", "transcribe", "run", "report"];
const LABELS = ["Upload", "Transcribe", "Onolys scoring", "Report"];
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
    expect(t.steps.map((s) => s.label)).not.toContain("Confirm speaker");
    expect(t.steps.map((s) => s.status[0]).join("")).toBe(statuses);
    expect(t.lines).toEqual(lines);
  });

  it("awaiting input with the goal missing reads 'Waiting for your change goal'", () => {
    const t = deriveTimeline(doc("awaiting_input", { ...T }, {}));
    expect(t.lines).toEqual(["Waiting for your change goal"]);
  });
});

describe("deriveTimeline: sub-labels", () => {
  it.each([
    ["validating", "transcribe", "Checking audio"],
    ["transcribing", "transcribe", undefined],
    ["running", "run", "Coding the session"],
    ["awaiting_input", "transcribe", undefined],
    ["failed", "transcribe", undefined],
  ] as const)("%s puts %j sub-label on %s only", (state, key, sub) => {
    const t = deriveTimeline(doc(state, { ...T }, {}));
    expect(t.steps.find((s) => s.key === key)?.subLabel).toBe(sub);
    expect(t.steps.filter((s) => s.subLabel)).toHaveLength(sub ? 1 : 0);
  });
});

describe("deriveTimeline: hint", () => {
  const UPLOAD = "Keep this tab open until upload finishes";
  const WAITING = "We'll wait here for your choice";
  const HINTS: [SessionState, string | null][] = [
    ["created", UPLOAD],
    ["uploading", UPLOAD],
    ["upload_incomplete", UPLOAD],
    ["validating", null],
    ["transcribing", null],
    ["running", null],
    ["queued", "You can leave this page."],
    ["awaiting_input", WAITING],
    ["report_ready", null],
    ["failed", null],
    ["cancelled", null],
    ["upload_failed", null],
    ["deleting", null],
  ];
  it.each(HINTS)("%s -> %j", (state, hint) => {
    expect(deriveTimeline(doc(state, { ...T, ...R }, {})).hint).toBe(hint);
  });
  it("covers every state", () => {
    expect(HINTS.map(([s]) => s).sort()).toEqual([...STATES].sort());
  });
});

describe("deriveTimeline: every state x flag combination", () => {
  const bools = [false, true];
  const combos = STATES.flatMap((state) =>
    bools.flatMap((t) =>
      bools.map((r) => ({ state, transcript_ready: t, rating_submitted: r })),
    ),
  );

  it.each(combos)("%o has coherent steps and copy", (c) => {
    {
      const t = deriveTimeline({ ...c, step: null, error_code: null });
      expect(t.steps).toHaveLength(4);
      expect(t.lines.length).toBeGreaterThan(0);
      expect(t.lines.every((l) => l.trim().length > 0)).toBe(true);
      const byKey = Object.fromEntries(t.steps.map((s) => [s.key, s.status]));
      const terminalPending = ["deleting", "cancelled", "upload_failed"].includes(c.state);
      if (terminalPending) {
        expect(t.steps.every((s) => s.status === "pending")).toBe(true);
      }
      if (c.state === "report_ready") expect(byKey.report).toBe("done");
      if (c.state !== "report_ready") expect(byKey.report).toBe("pending");
      expect(t.steps.filter((s) => s.status === "failed")).toHaveLength(c.state === "failed" ? 1 : 0);
      const copy = t.lines.join(" ");
      if (c.state === "awaiting_input") {
        expect(copy).not.toMatch(/speaker|clinician/i);
        expect(copy.includes("Waiting for your change goal")).toBe(!c.rating_submitted);
      }
      expect(copy).not.toMatch(/Check audio|Session setup|under 5 minutes/);
    }
  });
});

describe("deriveTimeline: extras", () => {
  const base = { state: "running" as const, step: "tips", error_code: null, ...none, ...T, ...R };

  it("puts the sub-label from step on the running step only", () => {
    const t = deriveTimeline(base);
    expect(t.steps.find((s) => s.key === "run")?.subLabel).toBe("Writing tips");
    expect(t.steps.filter((s) => s.subLabel)).toHaveLength(1);
  });

  it("queued: run step pending with Waiting, the two plain lines, and the leave hint", () => {
    const t = deriveTimeline({ ...base, state: "queued", error_code: null, step: null, transcript_ready: true, rating_submitted: true });
    const run = t.steps.find((s) => s.key === "run")!;
    expect(run.status).toBe("pending");
    expect(run.subLabel).toBe("Waiting");
    expect(t.lines).toEqual(["Waiting for your other session to finish. It starts by itself."]);
    expect(t.hint).toBe("You can leave this page.");
    expect("capReached" in t).toBe(false);
  });
});
