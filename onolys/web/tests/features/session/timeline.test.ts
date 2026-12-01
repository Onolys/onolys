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
  "running",
  "report_ready",
  "failed",
  "cancelled",
  "deleting",
];

interface Flags {
  transcript_ready: boolean;
  speaker_confirmed: boolean;
  rating_submitted: boolean;
}
const none: Flags = { transcript_ready: false, speaker_confirmed: false, rating_submitted: false };
const T = { transcript_ready: true };
const S = { speaker_confirmed: true };
const R = { rating_submitted: true };

// Steps: upload, transcribe, speaker, run, report.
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
  ["created, goal already filled", "created", R, {}, "cpppp", ["Getting ready to upload your recording."]],
  ["uploading", "uploading", {}, {}, "cpppp", ["Uploading your recording."]],
  ["validating", "validating", {}, {}, "dcppp", ["Checking your audio."]],
  ["validating, goal filled early", "validating", R, {}, "dcppp", ["Checking your audio."]],
  ["transcribing", "transcribing", {}, {}, "dcppp", ["Transcribing the recording."]],
  ["transcribing, goal filled early", "transcribing", R, {}, "dcppp", ["Transcribing the recording."]],
  [
    "awaiting_input: speaker and goal missing",
    "awaiting_input",
    T,
    {},
    "ddcpp",
    ["Confirm who the clinician is", "Waiting for your change goal"],
  ],
  ["awaiting_input: speaker missing", "awaiting_input", { ...T, ...R }, {}, "ddcpp", ["Confirm who the clinician is"]],
  ["awaiting_input: goal missing", "awaiting_input", { ...T, ...S }, {}, "dddpp", ["Waiting for your change goal"]],
  ["awaiting_input: all in, starting", "awaiting_input", { ...T, ...S, ...R }, {}, "dddpp", ["Starting the rating."]],
  [
    "awaiting_input: cap reached",
    "awaiting_input",
    { ...T, ...S, ...R },
    { error_code: "daily_cap_reached" },
    "dddpp",
    ["You've reached today's limit. You can start the coding run after 9:00 AM."],
  ],
  ["running, code", "running", { ...T, ...S, ...R }, { step: "code" }, "dddcp", ["Coding the session"]],
  ["running, tips", "running", { ...T, ...S, ...R }, { step: "tips" }, "dddcp", ["Writing tips"]],
  ["running, assemble", "running", { ...T, ...S, ...R }, { step: "assemble" }, "dddcp", ["Building the report"]],
  ["running, no step yet", "running", { ...T, ...S, ...R }, { step: null }, "dddcp", ["Coding the session"]],
  ["running, unknown step", "running", { ...T, ...S, ...R }, { step: "zzz" }, "dddcp", ["Coding the session"]],
  ["report_ready", "report_ready", { ...T, ...S, ...R }, {}, "ddddd", ["Your report is ready."]],
  [
    "failed, file-check code, pre-transcript",
    "failed",
    {},
    { error_code: "audio_unreadable" },
    "dfppp",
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
    { ...T, ...S, ...R },
    { error_code: "internal_error", step: null },
    "dddfp",
    ["This session couldn't be completed."],
  ],
  [
    "failed during run, goal missing",
    "failed",
    { ...T, ...S },
    { error_code: "upstream_unavailable" },
    "dddfp",
    ["This session couldn't be completed."],
  ],
  ["deleting", "deleting", { ...T, ...S, ...R }, {}, "ppppp", ["Deleting this session."]],
  ["upload_incomplete", "upload_incomplete", {}, {}, "cpppp", ["Your upload didn't finish. Pick the file again to resume, or delete this session."]],
  ["cancelled", "cancelled", { ...T, ...S, ...R }, {}, "ppppp", ["This session was cancelled."]],
  ["upload_failed", "upload_failed", {}, {}, "ppppp", ["This session couldn't be completed."]],
];

const KEYS = ["upload", "transcribe", "speaker", "run", "report"];
const LABELS = ["Upload", "Transcribe", "Confirm speaker", "Onolys scoring", "Report"];
const doc = (state: SessionState, flags: Partial<Flags>, extra: { step?: string | null; error_code?: string | null }) => ({
  state,
  step: extra.step ?? null,
  error_code: extra.error_code ?? null,
  ...none,
  ...flags,
});

describe("deriveTimeline: table", () => {
  it.each(ROWS)("%s", (_name, state, flags, extra, statuses, lines) => {
    const t = deriveTimeline(doc(state, flags, extra), { resetsAt: "9:00 AM" });
    expect(t.steps.map((s) => s.key)).toEqual(KEYS);
    expect(t.steps.map((s) => s.label)).toEqual(LABELS);
    expect(t.steps.map((s) => s.status[0]).join("")).toBe(statuses);
    expect(t.lines).toEqual(lines);
  });

  it("awaiting input with the goal missing reads 'Waiting for your change goal'", () => {
    const t = deriveTimeline(doc("awaiting_input", { ...T, ...S }, {}));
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
    const t = deriveTimeline(doc(state, { ...T }, {}), {});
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
    ["awaiting_input", WAITING],
    ["report_ready", null],
    ["failed", null],
    ["cancelled", null],
    ["upload_failed", null],
    ["deleting", null],
  ];
  it.each(HINTS)("%s -> %j", (state, hint) => {
    expect(deriveTimeline(doc(state, { ...T, ...S, ...R }, {})).hint).toBe(hint);
  });
  it("covers every state", () => {
    expect(HINTS.map(([s]) => s).sort()).toEqual([...STATES].sort());
  });
});

describe("deriveTimeline: every state x flag combination", () => {
  const bools = [false, true];
  const combos = STATES.flatMap((state) =>
    bools.flatMap((t) =>
      bools.flatMap((s) =>
        bools.map((r) => ({ state, transcript_ready: t, speaker_confirmed: s, rating_submitted: r })),
      ),
    ),
  );

  it.each(combos)("%o has coherent steps and copy", (c) => {
    {
      const t = deriveTimeline({ ...c, step: null, error_code: null });
      expect(t.steps).toHaveLength(5);
      expect(t.lines.length).toBeGreaterThan(0);
      expect(t.lines.every((l) => l.trim().length > 0)).toBe(true);
      const byKey = Object.fromEntries(t.steps.map((s) => [s.key, s.status]));
      const terminalPending = ["deleting", "cancelled", "upload_failed"].includes(c.state);
      if (!terminalPending) {
        if (c.speaker_confirmed) expect(byKey.speaker).toBe("done");
      } else {
        expect(t.steps.every((s) => s.status === "pending")).toBe(true);
      }
      if (c.state === "report_ready") expect(byKey.report).toBe("done");
      if (c.state !== "report_ready") expect(byKey.report).toBe("pending");
      expect(t.steps.filter((s) => s.status === "failed")).toHaveLength(c.state === "failed" ? 1 : 0);
      const copy = t.lines.join(" ");
      if (c.state === "awaiting_input") {
        expect(copy.includes("Confirm who the clinician is")).toBe(!c.speaker_confirmed);
        expect(copy.includes("Waiting for your change goal")).toBe(!c.rating_submitted);
      }
      expect(copy).not.toMatch(/Check audio|Session setup|under 5 minutes/);
    }
  });
});

describe("deriveTimeline: extras", () => {
  const base = { state: "running" as const, step: "tips", error_code: null, ...none, ...T, ...S, ...R };

  it("puts the sub-label from step on the running step only", () => {
    const t = deriveTimeline(base);
    expect(t.steps.find((s) => s.key === "run")?.subLabel).toBe("Writing tips");
    expect(t.steps.filter((s) => s.subLabel)).toHaveLength(1);
  });

  it("flags the cap message with a Start action", () => {
    const t = deriveTimeline({ ...base, state: "awaiting_input", error_code: "daily_cap_reached" });
    expect(t.capReached).toBe(true);
    expect(t.lines[0]).toBe("You've reached today's limit.");
  });

  it("a start held by an active run offers Start with the concurrent message, not the reset time", () => {
    const t = deriveTimeline(
      { ...base, state: "awaiting_input", error_code: "concurrent_runs" },
      { resetsAt: "3:00 PM" },
    );
    expect(t.capReached).toBe(true);
    expect(t.lines).toEqual(["You already have a coding run in progress. Wait for it to finish."]);
    expect(t.lines.join(" ")).not.toMatch(/limit|3:00/i);
  });

  it("does not offer Start for a cap code outside awaiting_input", () => {
    expect(deriveTimeline({ ...base, state: "failed", error_code: "daily_cap_reached" }).capReached).toBe(false);
  });
});
