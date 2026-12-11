import { Ban, Clock } from 'lucide-react';
import type { RunSummary } from '../api';
import { isActiveRun } from './CancelRunDialog';
import './run.css';
import { Progress, Spinner, StatusChip, type ChipTone } from '@ds';

const OVERALL: Record<string, { label: string; tone: ChipTone }> = {
  queued: { label: 'Queued', tone: 'neutral' }, running: { label: 'Running', tone: 'progress' }, done: { label: 'Done', tone: 'done' },
  partial: { label: 'Partial', tone: 'wait' }, failed: { label: 'Failed', tone: 'failed' }, cancelled: { label: 'Cancelled', tone: 'muted' }, deleting: { label: 'Deleting', tone: 'muted' },
};
const spin = <Spinner />;

/** One chip per state (zero counts muted) plus a progress bar. Overall chip first; running/queued only while the run is active. */
export function RunStatusChips({ run }: { run: RunSummary }) {
  const active = isActiveRun(run);
  const cancelling = active && run.cancel_requested === true;
  const overall = run.status === 'deleting' && run.delete_error
    ? { label: 'Deletion failed', tone: 'failed' as const }
    : cancelling ? { label: 'Cancelling', tone: 'wait' as const } : OVERALL[run.status] ?? { label: run.status, tone: 'neutral' as const };
  const tone = (n: number, on: ChipTone): ChipTone => n === 0 ? 'muted' : on;
  const running = run.running_units ?? 0, queued = run.queued_units ?? 0;
  const percent = run.total_units > 0 ? Math.min(100, Math.round(run.completed_units / run.total_units * 100)) : 0;
  return <div className="run-status">
    <div className="run-chips" role="status" aria-label="Run status">
      <StatusChip tone={overall.tone}>{run.status === 'running' && !cancelling && spin}<b>{overall.label}</b></StatusChip>
      <StatusChip tone={tone(run.done_units, 'done')}>{`${run.done_units} of ${run.total_units} done`}</StatusChip>
      {active && <StatusChip tone={tone(running, 'progress')}>{spin}{`${running} running`}</StatusChip>}
      {active && <StatusChip tone={tone(queued, 'neutral')}><Clock aria-hidden="true" />{`${queued} queued`}</StatusChip>}
      <StatusChip tone={tone(run.failed_units, 'failed')}>{`${run.failed_units} failed`}</StatusChip>
      <StatusChip tone={run.cancelled_units === 0 ? 'muted' : 'neutral'}><Ban aria-hidden="true" />{`${run.cancelled_units} cancelled`}</StatusChip>
    </div>
    <Progress aria-label="Run progress" value={percent} title={`${percent}% finished`} />
  </div>;
}
