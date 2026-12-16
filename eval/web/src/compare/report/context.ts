import { createContext, useContext } from 'react';
import type { CompareNavigate } from '../CompareLink';
import type { CompareUrlState } from '../compareUrl';
import type { FailedCombo } from '../failedCombos';

/** Run-level facts charts use for navigation and failure indicators. */
export interface ReportContext {
  state: CompareUrlState;
  navigate: CompareNavigate;
  failed: ReadonlyMap<string, FailedCombo>;
  /** False when the report has no coding tabs to open (clinician detection). */
  linked: boolean;
}
export const ReportCtx = createContext<ReportContext>({
  state: { view: 'compare' }, navigate: () => undefined, failed: new Map(), linked: true,
});
export const /** Read the report's navigation state and failure metadata for charts. */ useReportContext = () => useContext(ReportCtx);
