import { createContext, useContext } from 'react';
import type { CompareNavigate } from '../CompareLink';
import type { CompareUrlState } from '../compareUrl';
import type { ReportCode } from '../compareApi';
import type { FailedCombo } from '../failedCombos';

/** Run-level facts charts use for navigation and failure indicators. */
export interface ReportContext {
  state: CompareUrlState;
  navigate: CompareNavigate;
  failed: ReadonlyMap<string, FailedCombo>;
  /** False when the report has no coding tabs to open (clinician detection). */
  linked: boolean;
  /** The report's canonical code list, in protocol order. */
  codes: ReportCode[];
}
export const ReportCtx = createContext<ReportContext>({
  state: { view: 'compare' }, navigate: () => undefined, failed: new Map(), linked: true, codes: [],
});
export const /** Read the report's navigation state and failure metadata for charts. */ useReportContext = () => useContext(ReportCtx);
