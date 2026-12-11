import { useRef, useState, type RefObject } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { ConfirmDialog } from '@ds';
import { TERMINAL_RUN_STATES } from '../constants';
import { apiKey } from '../queries';
import { errorMessage } from '../ui/errorMessage';
import { runName } from './RunStatus';
import type { EvalApi, RunSummary } from '../api';

export const /** Mirror the backend: only the owner may delete, and only a run in a finished state. */ canDeleteRun = (run: Pick<RunSummary, 'can_manage' | 'status'>) => run.can_manage === true && TERMINAL_RUN_STATES.some(status => status === run.status);

type Failure = { run: RunSummary; message: string };

/** Confirm, then delete every run in `runs`. Failed runs stay in the dialog with their reason so they can be retried; deleted ones are reported through `onDeleted`. */
export function DeleteRunsDialog({ api, runs, onClose, onDeleted, returnFocus }: {
  api: EvalApi; runs: RunSummary[] | null; onClose: () => void;
  onDeleted: (runIds: string[]) => void; returnFocus: RefObject<HTMLElement | null>;
}) {
  const queryClient = useQueryClient();
  const lock = useRef(false);
  const [pending, setPending] = useState(false);
  const [report, setReport] = useState<{ summary: string; failures: Failure[] } | null>(null);
  const targets = report ? report.failures.map(failure => failure.run) : runs ?? [];
  const close = () => { if (!lock.current) { setReport(null); onClose(); } };
  const confirm = async () => {
    if (!targets.length || lock.current) return;
    lock.current = true; setPending(true);
    const results = await Promise.allSettled(targets.map(run => api.deleteRun(run.run_id)));
    const failures = results.flatMap((result, index): Failure[] => result.status === 'rejected' ? [{ run: targets[index], message: errorMessage(result.reason) }] : []);
    const deleted = targets.filter((_, index) => results[index].status === 'fulfilled').map(run => run.run_id);
    lock.current = false; setPending(false);
    if (deleted.length) { void queryClient.invalidateQueries({ queryKey: ['runs', apiKey(api)] }); onDeleted(deleted); }
    if (failures.length) setReport({ summary: deleted.length ? `Deleted ${deleted.length} of ${targets.length}. Could not delete:` : 'Could not delete:', failures });
    else { setReport(null); onClose(); }
  };
  const reports = targets.reduce((sum, run) => sum + run.done_units, 0);
  const units = targets.reduce((sum, run) => sum + run.total_units, 0);
  return <ConfirmDialog open={runs !== null} busy={pending} title={targets.length === 1 ? `Delete run ${runName(targets[0])}?` : `Delete ${targets.length} runs?`}
    description={`${units} units, ${reports} saved reports (each is one output file); datasets, gold and sessions stay. This cannot be undone.`}
    confirmLabel="Delete" onConfirm={() => void confirm()} onCancel={close} onClosed={() => returnFocus.current?.focus()}>
    {report && <div role="alert">{report.summary}<ul>{report.failures.map(({ run, message }) => <li key={run.run_id}>{runName(run)}: {message}</li>)}</ul></div>}
  </ConfirmDialog>;
}
