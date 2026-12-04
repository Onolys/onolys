/** The sections of a report document: At a glance, Feedback, Behaviour counts, coded transcript. */
import type { ReactNode } from "react";
import { useCallback, useId, useRef } from "react";
import type { components } from "../../api/schema";
import type { Report } from "../../api/report";
import { track } from "../../app/analytics";
import type { EventParams } from "../../app/analytics/events";
import type { CodedRow, TurnsState } from "./codedRows";
import {
  Button,
  Card,
  Section,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  StatusChip,
  LINK_BTN,
  NOTE,
} from "@ds";
import { CODE_META } from "./codeMeta";
import { CodeChip } from "./CodeChip";
import { useCodedDialog } from "./codedDialogContext";
import { UtteranceLink } from "./UtteranceLink";
import { GlobalComment } from "./GlobalComment";
import { CELL, FORMULA, GLOBAL_LABEL, GROUPS, LABEL, STATUS, TBL, TH } from "./reportText";

type Turn = components["schemas"]["TranscriptTurn"];

const SUMMARY_LABELS = { score: "Summary score", value: "Value", fair: "Fair", good: "Good", status: "Status" };
const COUNT_LABELS = { code: "Code", behaviour: "Behaviour", count: "Count" };

/** Associate each table cell with its column header and optional group header. */
function tableCellLabels<K extends string>(tableId: string, labels: Record<K, string>) {
  return (key: K, groupId?: string) => ({
    label: labels[key],
    headers: groupId ? `${tableId}-${key} ${groupId}` : `${tableId}-${key}`,
  });
}

type ReportSection = EventParams<"report_section_view">["section"];

/** Label each section for assistive technology and count its first appearance in the viewport. */
function TitledSection({ id, title, children, visible = true }: {
  id: ReportSection;
  title: string;
  children: ReactNode;
  visible?: boolean;
}) {
  const counted = useRef(false);
  const observeSection = useCallback((section: HTMLElement | null) => {
    if (!section || counted.current || typeof IntersectionObserver === "undefined") return;
    let observing = true;
    const observer = new IntersectionObserver((entries) => {
      if (!observing || counted.current || !entries.some((entry) => entry.isIntersecting)) return;
      counted.current = true;
      observer.unobserve(section);
      track("report_section_view", { section: id });
    });
    observer.observe(section);
    return () => {
      observing = false;
      observer.disconnect();
    };
  }, [id]);

  if (!visible) return null;
  return (
    <Section ref={observeSection} id={id} aria-labelledby={`${id}-h`} className="grid grid-cols-1 gap-4 space-y-0 border-t border-border pt-8">
      <h2 id={`${id}-h`} className="m-0 text-lg font-semibold leading-tight text-balance">
        {title}
      </h2>
      {children}
    </Section>
  );
}

/** An absent value: a dash a screen reader hears as "no data". */
const NO_DATA = (
  <span role="img" aria-label="no data">
    –
  </span>
);

const /** Show a dash for missing scores, whole numbers for totals, and a percent for complex reflections. */ valueText = (id: string, v: number | null | undefined) => {
  if (v === null || v === undefined) return "–";
  if (id === "pct_cr") return `${Math.round(v * 100)}%`;
  if (id.startsWith("total_")) return String(Math.round(v));
  return v.toFixed(1);
};

/** Bring global ratings and their evidence together with summary scores and threshold comparisons. */
export function Glance({ r, turns }: { r: Report; turns: readonly Turn[] | null }) {
  const summaryId = useId();
  const summaryCell = tableCellLabels(summaryId, SUMMARY_LABELS);
  const labels = new Map((r.scorecard ?? []).map((s) => [s.item_id, s.label]));
  return (
    <TitledSection id="glance" title="At a glance">
      <ul className="m-0 grid list-none grid-cols-1 rounded-md border border-border p-0">
        {(r.globals ?? []).map((g) => {
          const score = g.onolys?.score ?? null;
          return (
            <li
              key={g.item_id}
              data-global=""
              className="grid items-center gap-x-5 gap-y-2 border-b border-border p-4 last:border-b-0 sm:grid-cols-[190px_150px_minmax(0,1fr)]"
            >
              <span className="font-semibold">
                {labels.get(g.item_id) ?? GLOBAL_LABEL[g.item_id] ?? g.item_id}
              </span>
              <span
                className="flex items-center gap-1"
                data-scale=""
                role="img"
                aria-label={score === null ? "No score" : `${score} out of 5`}
              >
                {[1, 2, 3, 4, 5].map((i) => (
                  <span
                    key={i}
                    data-segment=""
                    data-on={score !== null && i <= score ? "" : undefined}
                    className="block h-2 w-5 rounded-sm bg-muted data-[on]:bg-primary"
                  />
                ))}
                <span className="ml-2 whitespace-nowrap font-bold">
                  {score ?? "–"} <small className="text-xs font-normal text-muted-foreground">/ 5</small>
                </span>
              </span>
              <span className="min-w-0 text-sm text-muted-foreground">
                <GlobalComment global={g} turns={turns} />
              </span>
            </li>
          );
        })}
      </ul>
      <div className={TBL}>
        <Table aria-label="Summary scores">
          <TableHeader>
            <TableRow className="bg-muted hover:bg-muted">
              {Object.entries(SUMMARY_LABELS).map(([key, label]) => (
                <TableHead key={key} id={`${summaryId}-${key}`} className={key === "score" || key === "status" ? TH : `${TH} text-right`}>
                  {label}
                </TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            {(r.summaries ?? []).map((s) => {
              const ref = s.reference;
              const st = ref ? STATUS[s.onolys.label ?? ""] : undefined;
              return (
                <TableRow key={s.id}>
                  <TableCell className={CELL} {...summaryCell("score")}>
                    {s.label}
                    {FORMULA[s.id] ? (
                      <>
                        {" "}
                        <span className="text-[0.8125rem] text-muted-foreground">{FORMULA[s.id]}</span>
                      </>
                    ) : null}
                  </TableCell>
                  <TableCell className={`${CELL} text-right`} {...summaryCell("value")}>{valueText(s.id, s.onolys.value)}</TableCell>
                  <TableCell className={`${CELL} text-right`} {...summaryCell("fair")}>
                    {ref ? valueText(s.id, ref.fair) : "–"}
                  </TableCell>
                  <TableCell className={`${CELL} text-right`} {...summaryCell("good")}>
                    {ref ? valueText(s.id, ref.good) : "–"}
                  </TableCell>
                  <TableCell className={CELL} {...summaryCell("status")}>
                    {!ref ? (
                      <span className="text-muted-foreground">No reference level</span>
                    ) : st ? (
                      <StatusChip tone={st.tone}>{st.text}</StatusChip>
                    ) : null}
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </div>
      <p className="text-xs text-muted-foreground">
        Fair and good are reference levels, not pass marks.
      </p>
    </TitledSection>
  );
}

/** Present the suggestions in priority order with links to the utterances behind them. */
export function Feedback({ r, turns }: { r: Report; turns: readonly Turn[] | null }) {
  const tips = [...(r.tips ?? [])].sort((a, b) => a.rank - b.rank);
  const index = new Map((turns ?? []).map((t, i) => [t.id, i + 1]));
  return (
    <TitledSection id="feedback" title="Feedback: ideas to try" visible={tips.length > 0}>
      <p className={NOTE}>
        Listed in order of priority. Start with the first.
      </p>
      <ol className="m-0 grid list-none grid-cols-1 gap-5 p-0">
        {tips.map((t) => {
          const n = index.get(t.quote.turn_id);
          return (
            <li key={t.rank} data-tip="">
              <Card className="grid grid-cols-1 gap-x-4 gap-y-0 p-5 sm:grid-cols-[36px_minmax(0,1fr)]">
              <span className="mb-2 grid size-8 place-items-center rounded-full bg-primary font-bold text-primary-foreground sm:mb-0">{t.rank}</span>
              <div className="mb-4 mt-[3px] flex flex-wrap items-center gap-x-2.5 gap-y-1.5 font-semibold">
                <h3 className="m-0 text-base font-semibold">{t.title || `${CODE_META[t.item_id]?.label ?? GLOBAL_LABEL[t.item_id] ?? "Response"}: an idea to try`}</h3> <CodeChip id={t.item_id} />
              </div>
              <div className="grid grid-cols-1 gap-4 sm:col-start-2">
                {t.observation ? <p className={NOTE}>{t.observation}</p> : null}
                <div className="rounded-md bg-score-low-bg px-3.5 py-3">
                  <span className={`${LABEL} mb-1 text-score-low`}>What was said</span>
                  <blockquote className="m-0 text-base font-normal text-score-low">
                    “{t.quote.text}”
                    {n !== undefined ? (
                      <cite className="ml-1.5 whitespace-nowrap text-xs not-italic text-muted-foreground">
                        Utterance <UtteranceLink n={n} />
                      </cite>
                    ) : null}
                  </blockquote>
                </div>
                <div data-try="" className="rounded-md bg-muted px-3.5 py-3">
                  <span className={`${LABEL} mb-1 text-primary`}>Try instead</span>
                  <p data-eg="" className="text-base font-normal text-primary">{t.alternative}</p>
                </div>
                <div>
                  <span className={`${LABEL} mb-1`}>Why it matters</span>
                  <p>{t.why_it_matters}</p>
                </div>
              </div>
              </Card>
            </li>
          );
        })}
      </ol>
    </TitledSection>
  );
}

/** Round grouped behavior counts after summing the means and display a dash for missing data. */
export function Counts({ r }: { r: Report }) {
  const countsId = useId();
  const countCell = tableCellLabels(countsId, COUNT_LABELS);
  // Keep the unrounded means: a total is round(sum of means), not the sum of the rounded rows.
  // A behaviour with no onolys_count has no data: it is left out (shown as a dash), never counted as 0.
  const means = new Map<string, number>();
  for (const b of r.behaviours ?? []) {
    const v = b.onolys_count?.mean ?? b.onolys_count?.values?.[0];
    if (typeof v === "number") means.set(b.item_id, v);
  }
  const counts = new Map([...means].map(([id, v]) => [id, Math.round(v)]));
  const sum = (ids: string[]) =>
    ids.some((id) => means.has(id))
      ? String(Math.round(ids.reduce((a, id) => a + (means.get(id) ?? 0), 0)))
      : NO_DATA;
  return (
    <TitledSection id="counts" title="Behaviour counts">
      <div className={TBL}>
        <Table aria-label="Behaviour counts">
          <TableHeader>
            <TableRow className="bg-muted hover:bg-muted">
              {Object.entries(COUNT_LABELS).map(([key, label]) => (
                <TableHead key={key} id={`${countsId}-${key}`} className={key === "count" ? `${TH} text-right` : TH}>
                  {label}
                </TableHead>
              ))}
            </TableRow>
          </TableHeader>
          {GROUPS.map((g, index) => {
            const groupId = `${countsId}-group-${index}`;
            return (
              <TableBody key={g.title}>
                <TableRow className="bg-muted hover:bg-muted">
                  <TableHead id={groupId} scope="rowgroup" colSpan={Object.keys(COUNT_LABELS).length} className={`${TH} h-auto py-1.5`}>
                    {g.title}
                  </TableHead>
                </TableRow>
                {g.ids.map((id) => (
                  <TableRow key={id}>
                    <TableCell className={CELL} {...countCell("code", groupId)}>
                      <CodeChip id={id} />
                    </TableCell>
                    <TableCell className={CELL} {...countCell("behaviour", groupId)}>{CODE_META[id]?.label ?? id}</TableCell>
                    <TableCell className={`${CELL} text-right`} {...countCell("count", groupId)}>{counts.get(id) ?? NO_DATA}</TableCell>
                  </TableRow>
                ))}
                {g.total ? (
                  <TableRow className="bg-muted font-semibold">
                    <TableCell />
                    <TableCell className={CELL} {...countCell("behaviour", groupId)}>{g.total.label}</TableCell>
                    <TableCell className={`${CELL} text-right`} {...countCell("count", groupId)}>{sum(g.total.ids)}</TableCell>
                  </TableRow>
                ) : null}
              </TableBody>
            );
          })}
        </Table>
      </div>
    </TitledSection>
  );
}

/** Show the utterance count when available and offer a retry if loading the transcript fails. */
export function TranscriptSection({
  turns,
  rows,
  practitioner,
}: {
  turns: TurnsState;
  rows: readonly CodedRow[];
  practitioner: number;
}) {
  const { open } = useCodedDialog();
  return (
    <TitledSection id="transcript" title="Coded transcript">
      {turns.status === "ready" ? (
        <p className={NOTE}>
          {rows.length} utterances, {practitioner} from the practitioner. Each
          code shows the reason it was given.
        </p>
      ) : null}
      {turns.status === "error" ? (
        <p className={NOTE}>
          We couldn't load the transcript.{" "}
          {turns.retry ? (
            <Button type="button" variant="link" className={`${LINK_BTN} inline h-auto min-h-0 py-0 align-baseline`} onClick={turns.retry}>
              Try again
            </Button>
          ) : null}
        </p>
      ) : null}
      <div>
        <Button
          type="button"
          data-track="coded_transcript_open"
          disabled={turns.status === "loading"}
          onClick={() => open()}
        >
          {turns.status === "loading"
            ? "Loading transcript…"
            : "Open coded transcript"}
        </Button>
      </div>
    </TitledSection>
  );
}
