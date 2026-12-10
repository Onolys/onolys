import { Badge, formatDate } from '@ds';
import type { RunSummary } from '../api';
import { ERROR_CATALOG } from './errorCatalog';

export type PartialRunStatus = Pick<RunSummary, 'status' | 'cancelled_at' | 'done_units' | 'total_units'>;
/** Describe a partial result with the completed count and the cancellation time when available. */
export function partialStatusText(run: PartialRunStatus): string | null {
  if (run.status !== 'partial') return null;
  return `Partial — ${run.cancelled_at ? `cancelled at ${formatDate(run.cancelled_at, { time: true })}, ` : ''}${run.done_units} of ${run.total_units} runs done`;
}
/** Give recovery advice for known run failures and identify any other stored code. */
export function runErrorMessage(run: Pick<RunSummary, 'status' | 'error'>): string | null {
  if (run.status !== 'failed' || !run.error) return null;
  const { code } = run.error;
  if (Object.hasOwn(ERROR_CATALOG, code)) {
    const entry = ERROR_CATALOG[code];
    return `${entry.explanation} ${entry.fix}`;
  }
  return `Run failed: ${code}`;
}
/** Announce a failed run's message as an alert when there is an error to show. */
export function RunErrorNote({ run }: { run: Pick<RunSummary, 'status' | 'error'> }) {
  const message = runErrorMessage(run);
  return message ? <p role="alert">{message}</p> : null;
}
/** Show partial completion in one badge or put the detail below a compact badge. */
export function PartialBadge({ run, short = false }: { run: PartialRunStatus; short?: boolean }) {
  const text = partialStatusText(run);
  if (!text) return null;
  if (short) return <><Badge variant="outline" data-partial-badge><span aria-hidden="true">◐ </span>Partial</Badge><span className="block text-sm text-muted-foreground" data-partial-detail>{text.replace(/^Partial — /, '')}</span></>;
  return <Badge variant="outline" className="max-w-full whitespace-normal" data-partial-badge><span aria-hidden="true">◐ </span>{text}</Badge>;
}
