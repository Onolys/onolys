import { Ban } from 'lucide-react';
import type { RunSummary } from '../api';
import { isActiveRun } from './CancelRunDialog';
import { RunProgressBadge } from './RunStatus';
import './run.css';
import { Progress, StatusChip, type ChipTone } from '@ds';

const OVERALL: Record<string, { label: string; tone: ChipTone }> = {
  done: { label: 'Done', tone: 'done' },
  partial: { label: 'Partial', tone: 'wait' }, failed: { label: 'Failed', tone: 'failed' }, cancelled: { label: 'Cancelled', tone: 'muted' }, deleting: { label: 'Deleting', tone: 'muted' },
};

/** Show one progress chip while active and report outcome counts after processing. */
export function RunStatusChips({ run }: { run: RunSummary }) {
  const active = isActiveRun(run);
  const overall = run.status === 'deleting' && run.delete_error
    ? { label: 'Deletion failed', tone: 'failed' as const }
    : OVERALL[run.status] ?? { label: run.status, tone: 'neutral' as const };
  const tone = (n: number, on: ChipTone): ChipTone => n === 0 ? 'muted' : on;
  const percent = run.total_units > 0 ? Math.min(100, Math.round(run.completed_units / run.total_units * 100)) : 0;
  return <div className="run-status">
    <div className="run-chips" role="status" aria-label="Run status">
      {active ? <RunProgressBadge run={run} /> : <>
        <StatusChip tone={overall.tone}><b>{overall.label}</b></StatusChip>
        <StatusChip tone={tone(run.done_units, 'done')}>{`${run.done_units} of ${run.total_units} done`}</StatusChip>
        <StatusChip tone={tone(run.failed_units, 'failed')}>{`${run.failed_units} failed`}</StatusChip>
        <StatusChip tone={tone(run.cancelled_units, 'neutral')}><Ban aria-hidden="true" />{`${run.cancelled_units} cancelled`}</StatusChip>
      </>}
    </div>
    <Progress aria-label="Run progress" value={percent} title={`${percent}% finished`} />
  </div>;
}
