/** Fixed report text and shared table styles: labels, formulas, status chips, behaviour groups. */
import type { ChipTone } from "@ds";
import type { Report } from "../../api/report";

export const GLOBAL_LABEL: Record<string, string> = {
  cct: "Cultivating Change Talk",
  sst: "Softening Sustain Talk",
  partnership: "Partnership",
  empathy: "Empathy",
};
export const FORMULA: Record<string, string> = {
  technical: "(CCT + SST) / 2",
  relational: "(PAR + EMP) / 2",
  pct_cr: "CR / (SR + CR)",
  reflection_question_ratio: "(SR + CR) / Q",
  total_mia: "Seek + AF + EA",
  total_mina: "Confront + Persuade",
};
// Reused StatusChip tones: failed = low, wait = fair, done = good (the visible text always says the status).
export const STATUS: Record<string, { text: string; tone: ChipTone }> = {
  below_fair: { text: "Below fair", tone: "failed" },
  fair: { text: "Fair", tone: "wait" },
  good: { text: "Good", tone: "done" },
};
export const TH = "text-xs font-semibold uppercase tracking-wider text-muted-foreground";
export const TBL = "rounded-md border border-border";
export const CELL = "align-top";
export const LABEL = "block text-[0.6875rem] font-semibold uppercase tracking-widest text-muted-foreground";
export const GROUPS: {
  title: string;
  ids: string[];
  total?: { label: string; ids: string[] };
}[] = [
  {
    title: "Information & persuasion",
    ids: ["gi", "persuade", "persuade_permission"],
  },
  { title: "Questions & reflections", ids: ["question", "sr", "cr"] },
  {
    title: "MI-adherent",
    ids: ["affirm", "seek_collab", "emphasize_autonomy"],
    total: {
      label: "Total MI-adherent",
      ids: ["affirm", "seek_collab", "emphasize_autonomy"],
    },
  },
  {
    title: "MI non-adherent",
    ids: ["confront"],
    total: {
      label: "Total MI non-adherent (Confront + Persuade)",
      ids: ["confront", "persuade"],
    },
  },
];

const /** Show a millisecond offset as minutes and zero-padded seconds, dropping fractional seconds. */ mmss = (ms: number) =>
  `${Math.floor(ms / 60000)}:${String(Math.floor(ms / 1000) % 60).padStart(2, "0")}`;

/** Describe the coded excerpt by utterance numbers or timestamps and otherwise label the full conversation. */
export function spanText(r: Report, n: number | null): string {
  const s = r.header.coded_span;
  if (s?.start_turn != null && s.end_turn != null)
    return `Utterances ${s.start_turn + 1} to ${s.end_turn}`;
  if (s?.start_ms != null && s.end_ms != null)
    return `${mmss(s.start_ms)} to ${mmss(s.end_ms)}`;
  return n === null
    ? "Full conversation"
    : `Full conversation (${n} utterances)`;
}
