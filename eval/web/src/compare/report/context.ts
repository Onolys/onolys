import { createContext, useContext } from 'react';
import type { CompareNavigate } from '../CompareLink';
import type { CompareUrlState } from '../compareUrl';
import type { FailedCombo } from '../failedCombos';
import type { SessionLabels } from '../sessionLabel';

/** Run-level facts charts read without prop drilling: links, labels, failed combos. */
export interface ReportContext {
  state: CompareUrlState; navigate: CompareNavigate; labels: SessionLabels;
  comboLabels: ReadonlyMap<string, string>; failed: ReadonlyMap<string, FailedCombo>; hasHuman: boolean;
  /** False when the report has no coding tabs to open (clinician detection). */
  linked: boolean;
}
export const defaultContext: ReportContext = {
  state: { view: 'compare' }, navigate: () => undefined, labels: {}, comboLabels: new Map(), failed: new Map(), hasHuman: true, linked: true,
};
export const ReportCtx = createContext<ReportContext>(defaultContext);
export const /** Read the report's navigation state, display labels and failure metadata for charts. */ useReportContext = () => useContext(ReportCtx);
