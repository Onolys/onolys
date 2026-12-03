/** Fixed report text and shared table styles: labels, formulas, status chips, warning notes, behaviour groups. */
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
const WARNING_TEXT: Record<string, string> = {
  short_session: "This session is shorter than 10 minutes, so global ratings may be harder to judge.",
  fewer_tips: "We could only find a few tips this time.",
  tips_failed: "We couldn't write tips this time.",
  // Per-run engine codes (they can repeat per item; the notes below show each message once).
  quote_not_found: "Some quotes could not be matched to the transcript, so they were left out.",
  unknown_speaker: "Some utterances had an unknown speaker and were treated as coming from someone other than the practitioner.",
  language_not_validated: "This coding system has not been validated for the session's language. Interpret the results with care.",
  overlap: "Some coded lines overlapped, so only one code was kept for them.",
  insufficient_evidence: "For some items there was not enough evidence in the transcript to be sure.",
  capped: "Some scores were limited because the evidence was thin.",
  reflection_judgment_missing: "Some reflections were skipped in the second review and kept their original codes.",
  reason_withheld_tone: "Some written reasons were left out because their wording was not suitable to show.",
};
const GENERIC_WARNING = "Some parts of this report had a processing note.";
/** Plain-language notes for the report's warnings: known codes by their text, unknown ones as one generic line, each message once. */
export function warningNotes(warnings: Report["warnings"]): string[] {
  const entries = warnings ?? [];
  const affected = entries.find(({ code, affected_turn_count: count }) =>
    code === "unknown_speaker" && typeof count === "number" && Number.isSafeInteger(count) && count > 0
  )?.affected_turn_count;
  return [...new Set(entries.map(({ code }) => {
    const note = Object.hasOwn(WARNING_TEXT, code) ? WARNING_TEXT[code] : GENERIC_WARNING;
    return code === "unknown_speaker" && affected
      ? `${note} ${affected} ${affected === 1 ? "utterance" : "utterances"} affected in the transcript.`
      : note;
  }))];
}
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
