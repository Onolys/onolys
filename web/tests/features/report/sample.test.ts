import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import Ajv2020 from "ajv/dist/2020";
import { describe, expect, it } from "vitest";
import type { Line, Report } from "@/api/report";
import { drinkingSampleNotCoded, drinkingSampleReport, drinkingSampleTurns } from "@/features/report/sample";
import { buildCodedRows, countsFromRows, evidenceUtterances } from "@/features/report/codedRows";

const cpSlice = (text: string, start: number, end: number) =>
  Array.from(text).slice(start, end).join("");

function allLines(r: Report): Line[] {
  const lines: Line[] = [];
  for (const g of r.globals) {
    lines.push(...g.onolys.evidence, ...g.explanation.onolys_lines, ...g.explanation.clinician_support_lines);
  }
  for (const b of r.behaviours) {
    lines.push(...b.instances, ...b.explanation.onolys_lines, ...b.explanation.clinician_support_lines);
  }
  for (const it of r.reasons_audit.items) for (const c of it.claims) lines.push(...c.evidence);
  for (const t of r.tips) lines.push({ ...t.quote, quote: t.quote.text });
  return lines;
}

describe("public sample content", () => {
  const r = drinkingSampleReport;
  const turns = drinkingSampleTurns;
  const rows = buildCodedRows(turns, r, { notCoded: drinkingSampleNotCoded });
  const val = (id: string) => r.scorecard.find((s) => s.item_id === id)?.onolys.value;

  it("has 54 turns, 27 practitioner, ids t1..t54, P=spk_0 clinician, C=spk_1 client", () => {
    expect(turns).toHaveLength(54);
    expect(turns.map((t) => t.id)).toEqual(Array.from({ length: 54 }, (_, i) => `t${i + 1}`));
    const p = turns.filter((t) => t.role === "clinician");
    expect(p).toHaveLength(27);
    expect(p.every((t) => t.speaker === "spk_0")).toBe(true);
    expect(turns.filter((t) => t.role === "client").every((t) => t.speaker === "spk_1")).toBe(true);
    expect(turns[0].text).toBe("Thanks for making time. To start, what has been on your mind about your drinking?");
    expect(r.header.subject_speaker).toBe("spk_0");
    expect(r.header.change_goal).toBe("Cut down on drinking");
  });

  it("counts match the coded transcript", () => {
    expect(countsFromRows(rows)).toEqual({
      question: 7, sr: 5, cr: 7, gi: 1, persuade: 1, persuade_permission: 3,
      affirm: 2, seek_collab: 2, emphasize_autonomy: 2, confront: 1,
    });
    for (const b of r.behaviours) {
      expect(b.onolys_count.mean).toBe(b.instances.length);
      expect(b.instances_total).toBe(b.instances.length);
      expect(b.instances.every((i) => i.rationale.length > 0)).toBe(true);
    }
  });

  it("totals: MI-adherent 6, non-adherent 2", () => {
    const c = countsFromRows(rows);
    expect(c.seek_collab + c.affirm + c.emphasize_autonomy).toBe(6);
    expect(c.confront + c.persuade).toBe(2);
  });

  it("multi-code rows keep one rationale per instance; turn 53 is the only not-coded turn", () => {
    for (const n of [29, 33, 35, 39, 49]) expect(rows[n - 1].codes).toHaveLength(2);
    expect(rows[28].codes.map((c) => c.item_id)).toEqual(["emphasize_autonomy", "persuade_permission"]);
    expect(rows[32].codes.map((c) => c.item_id)).toEqual(["emphasize_autonomy", "question"]);
    expect(rows[34].codes.map((c) => c.item_id)).toEqual(["affirm", "question"]);
    expect(rows[38].codes.map((c) => c.item_id)).toEqual(["gi", "question"]);
    expect(rows[48].codes.map((c) => c.item_id)).toEqual(["affirm", "seek_collab"]);
    expect(rows[28].why).toHaveLength(2);
    expect(rows.filter((x) => x.notCoded).map((x) => x.turn_id)).toEqual(["t53"]);
    expect(rows.filter((x) => x.uncoded).map((x) => x.turn_id)).toEqual(["t53"]);
    expect(rows.filter((x) => x.speaker === "C").every((x) => x.codes.length === 0)).toBe(true);
    expect(rows[0].why).toEqual(["Open question that invites the client's view"]);
  });

  it("globals are CCT 2, SST 2, PAR 2, EMP 3 with reasons and evidence", () => {
    expect([val("cct"), val("sst"), val("partnership"), val("empathy")]).toEqual([2, 2, 2, 3]);
    expect(r.globals.map((g) => g.onolys.score)).toEqual([2, 2, 2, 3]);
    expect(r.globals.every((g) => (g.onolys.reason ?? "").length > 0)).toBe(true);
    const ev = Object.fromEntries(r.globals.map((g) => [g.item_id, evidenceUtterances(g, turns)]));
    expect(ev).toEqual({
      cct: [18, 19, 31, 40, 41],
      sst: [9, 17, 21, 25, 26, 30, 31, 32],
      partnership: [25, 27, 31, 32, 33],
      empathy: [3, 7, 21, 25, 31],
    });
  });

  it("summaries match the sample counts and global ratings", () => {
    const s = Object.fromEntries(r.summaries.map((x) => [x.id, x]));
    expect(r.summaries).toHaveLength(6);
    expect(s.technical.onolys).toEqual({ value: 2, label: "below_fair" });
    expect(s.technical.reference).toEqual({ fair: 3, good: 4 });
    expect(s.relational.onolys).toEqual({ value: 2.5, label: "below_fair" });
    expect(s.relational.reference).toEqual({ fair: 3.5, good: 4 });
    expect(s.pct_cr.onolys.value).toBeCloseTo(7 / 12, 10);
    expect(s.pct_cr.onolys.label).toBe("good");
    expect(s.pct_cr.reference).toEqual({ fair: 0.4, good: 0.5 });
    expect(s.reflection_question_ratio.onolys.value).toBeCloseTo(12 / 7, 10);
    expect(s.reflection_question_ratio.onolys.label).toBe("fair");
    expect(s.reflection_question_ratio.reference).toEqual({ fair: 1, good: 2 });
    expect(s.total_mia.onolys).toEqual({ value: 6, label: null });
    expect(s.total_mia.reference).toBeNull();
    expect(s.total_mina.onolys).toEqual({ value: 2, label: null });
    expect(s.total_mina.reference).toBeNull();
    expect(r.summaries.every((x) => x.clinician === null)).toBe(true);
  });

  it("has no clinician rating and a skipped reasons audit", () => {
    expect(r.header.has_clinician_rating).toBe(false);
    expect(r.scorecard.every((x) => x.clinician.value === null && x.diff.status === "not_rated")).toBe(true);
    expect(r.reasons_audit).toEqual({ status: "skipped", items: [] });
  });

  it("3 tips by rank, quotes resolve inside their turns, evidence turn ids exist", () => {
    expect(r.tips.map((t) => [t.rank, t.item_id, t.quote.turn_id])).toEqual([
      [1, "confront", "t25"], [2, "persuade", "t31"], [3, "sr", "t19"],
    ]);
    expect(r.tips[0].observation).toBe("Arguing against cutting down closed the client off");
    expect(r.tips[2].quote.text).toBe("You snapped at your child.");
    for (const t of r.tips) {
      const turn = turns.find((x) => x.id === t.quote.turn_id)!;
      expect(cpSlice(turn.text, t.quote.start, t.quote.end)).toBe(t.quote.text);
      expect(t.alternative).toContain("\u201C");
      expect(t.why_it_matters.length).toBeGreaterThan(0);
    }
    const ids = new Set(turns.map((t) => t.id));
    const lines = allLines(r);
    for (const l of lines) {
      expect(ids.has(l.turn_id)).toBe(true);
      expect(cpSlice(turns.find((t) => t.id === l.turn_id)!.text, l.start, l.end)).toBe(l.quote);
    }
    for (const g of r.globals) expect(g.onolys.evidence.length).toBeGreaterThan(0);
  });
});

const repoRoot = resolve(__dirname, "../../../..");
const schema = JSON.parse(readFileSync(resolve(repoRoot, "engine/src/onolys_engine/evaluations/miti/schemas/report.schema.json"), "utf8"));
const validate = new Ajv2020({ allErrors: true, strict: false }).compile(schema);

const reports: [string, unknown][] = [
  ["public sample", drinkingSampleReport],
  ...["report_full.json", "report_partial.json", "report_no_rating.json"].map((name): [string, unknown] => [
    name,
    JSON.parse(readFileSync(resolve(repoRoot, `engine/src/onolys_engine/evaluations/miti/fixtures/evaluation/${name}`), "utf8")),
  ]),
];

describe.each(reports)("canonical report schema: %s", (_name, report) => {
  it("accepts the report", () => {
    const ok = validate(report);
    expect(ok ? [] : validate.errors?.map((error) => `${error.instancePath} ${error.message}`)).toEqual([]);
  });
});

describe("canonical report schema", () => {
  it("rejects an unknown extra field", () => {
    expect(validate({ ...drinkingSampleReport, bogus: 1 })).toBe(false);
  });
});

describe("public sample consistency", () => {
  it("records the whole fictional session and its short-session warning", () => {
    const duration = Math.ceil(Math.max(...drinkingSampleTurns.map((t) => t.end_ms ?? t.start_ms ?? 0)) / 1000);
    expect(drinkingSampleReport.header.coded_span).toBeNull();
    expect(drinkingSampleReport.run_info.miti.span).toEqual({ mode: "whole", duration_s: duration, seed: "sample" });
    expect(duration).toBeLessThan(600);
    expect(drinkingSampleReport.warnings).toEqual([
      { code: "short_session" },
      { code: "reflection_before_client_speech" },
    ]);
  });

  it("keeps every code, global and tip quotation anchored to the source text", () => {
    const lines = [
      ...drinkingSampleReport.behaviours.flatMap((b) => b.instances),
      ...drinkingSampleReport.globals.flatMap((g) => g.onolys.evidence),
      ...drinkingSampleReport.tips.map((t) => ({ ...t.quote, quote: t.quote.text })),
    ];
    for (const line of lines) {
      const source = drinkingSampleTurns.find((t) => t.id === line.turn_id);
      expect(source).toBeDefined();
      expect(Array.from(source!.text).slice(line.start, line.end).join("")).toBe(line.quote);
    }
  });
});
