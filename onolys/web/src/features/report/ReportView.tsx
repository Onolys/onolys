/**
 * Single-column report document: Header, At a glance, Feedback, Behaviour counts, coded
 * transcript section, Notes. Shared by real and sample reports; presentational, no fetching.
 * ReportView owns the coded-transcript dialog: it builds the rows once and mounts the provider, so
 * every utterance link (`useCodedDialog().open(n)`) and the "Open" button reach the same dialog.
 */
import type { ReactNode } from "react";
import { useMemo } from "react";
import type { Report } from "../../api/report";
import { buildCodedRows } from "./codedRows";
import type { TurnsState } from "./codedRows";
import { H1, formatDate } from "@ds";
import { CodedTranscriptProvider } from "./CodedTranscriptDialog";
import { Counts, Feedback, Glance, Notes, TranscriptSection } from "./ReportSections";
import { ReportIdDetails } from "./ReportIdDetails";
import { spanText } from "./reportText";

export type { TurnsState };

export interface ReportViewProps {
  report: Report;
  turns: TurnsState;
  /** Page title; the real page uses "Report", the sample "Sample report". */
  title?: string;
  /** Report identifier from the API envelope (absent for the public sample). */
  reportId?: string;
  /** Page-specific actions after the report. */
  footerSlot?: ReactNode;
  /** Extra header notices, or the sample's grey line. */
  headerSlot?: ReactNode;
  /** Practitioner turn ids shown as "Not coded" (sample only). */
  notCoded?: ReadonlySet<string>;
}

/** Assemble the report document and connect its evidence links to a single transcript dialog. */
export function ReportView({
  report: r,
  turns,
  title = "Report",
  headerSlot,
  reportId,
  footerSlot,
  notCoded,
}: ReportViewProps) {
  const list = turns.status === "ready" ? turns.turns : null;
  const { rows, unplaced } = useMemo(
    () =>
      turns.status === "ready"
        ? buildCodedRows(turns.turns, r, { notCoded })
        : { rows: [], unplaced: 0 },
    [turns, r, notCoded],
  );
  const practitioner = useMemo(
    () =>
      rows.filter((x) => x.speaker === "P" || x.codes.length > 0 || x.uncoded)
        .length,
    [rows],
  );
  const legendIds = useMemo(
    () => [...new Set((r.behaviours ?? []).map((b) => b.item_id))],
    [r],
  );
  return (
    <CodedTranscriptProvider
      turns={turns}
      rows={rows}
      practitioner={practitioner}
      legendIds={legendIds}
      showNotCodedLegend={!!notCoded && notCoded.size > 0}
    >
      <div data-report-view="" className="mx-auto grid w-full min-w-0 grid-cols-1 gap-8 tabular-nums">
        <header className="grid grid-cols-1 gap-2">
          <h1 className={`${H1} text-balance tracking-tight`}>{title}</h1>
          {r.header.change_goal ? (
            <p>
              <b>Change goal:</b> {r.header.change_goal}
            </p>
          ) : null}
          {headerSlot}
          {reportId ? <ReportIdDetails id={reportId} /> : null}
          <ul className="m-0 flex list-none flex-wrap gap-x-5 gap-y-1 p-0 text-[0.8125rem] text-muted-foreground">
            <li>
              <b className="font-medium text-foreground">Protocol</b> {r.header.protocol.label}
            </li>
            <li>
              <b className="font-medium text-foreground">Coded span</b> {spanText(r, list ? list.length : null)}
            </li>
            <li>
              <b className="font-medium text-foreground">Date</b> {formatDate(r.created_at)}
            </li>
          </ul>
        </header>
        <Glance r={r} turns={list} />
        <Feedback r={r} turns={list} />
        <Counts r={r} />
        <TranscriptSection
          turns={turns}
          rows={rows}
          practitioner={practitioner}
        />
        <Notes r={r} unplaced={unplaced} />
        {footerSlot}
      </div>
    </CodedTranscriptProvider>
  );
}
