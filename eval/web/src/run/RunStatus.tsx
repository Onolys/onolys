import { Badge, StatusChip, formatDate } from '@ds';
import type { RunSummary } from '../api';
import { TERMINAL_RUN_STATES } from '../constants';
import { isDetection } from '../tasks';
import { describeError } from './errorCatalog';

export const /** Identify a run's source by its dataset or upload ID. */ inputName = (run: RunSummary) => 'dataset_id' in run.input ? run.input.dataset_id : run.input.upload_id;
export const /** Fall back to the input ID when the launcher left the display name blank. */ runName = (run: RunSummary) => run.name || inputName(run);

type RunProgress = Pick<RunSummary, 'done_units' | 'total_units'>;
/** Spell out the compact count for assistive technology and tooltips. */
export function runProgressText(run: RunProgress): string {
  return `${run.done_units} of ${run.total_units} units done`;
}

/** Show the successful unit count with a full reading for assistive technology. */
export function RunProgressBadge({ run }: { run: RunProgress & Pick<RunSummary, 'cancel_requested'> }) {
  return <StatusChip tone={run.cancel_requested ? 'wait' : 'progress'}>
    <span className="tabular-nums" aria-hidden="true">{run.done_units}/{run.total_units}</span>
    <span className="sr-only">{runProgressText(run)}</span>
  </StatusChip>;
}

/** Allow finished detection failures to be compared so users can inspect cost and failure counts. */
export function canCompareRun(run: Pick<RunSummary, 'task' | 'status' | 'done_units' | 'failed_units'>): boolean {
  if (!TERMINAL_RUN_STATES.some(status => status === run.status)) return false;
  if (isDetection(run.task)) return run.done_units > 0 || run.failed_units > 0;
  return run.status !== 'failed' && run.done_units > 0;
}

export type PartialRunStatus = Pick<RunSummary, 'status' | 'cancelled_at' | 'done_units' | 'total_units'>;
/** Describe a partial result with the completed count and the cancellation time when available. */
export function partialStatusText(run: PartialRunStatus): string | null {
  if (run.status !== 'partial') return null;
  return `Partial — ${run.cancelled_at ? `cancelled at ${formatDate(run.cancelled_at, { time: true })}, ` : ''}${run.done_units} of ${run.total_units} runs done`;
}
/** Give recovery advice for a failed run. */
export function runErrorMessage(run: Pick<RunSummary, 'status' | 'error_code'>): string | null {
  if (run.status !== 'failed') return null;
  if (!run.error_code) return 'The run failed. Check the unit details or try again.';
  const { explanation, fix } = describeError(run.error_code);
  return `${explanation} ${fix}`;
}
/** Announce a failed run's message as an alert when there is an error to show. */
export function RunErrorNote({ run }: { run: Pick<RunSummary, 'status' | 'error_code'> }) {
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
