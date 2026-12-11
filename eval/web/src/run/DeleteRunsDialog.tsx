import { useEffect, useRef, useState, type RefObject } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { ConfirmDialog } from '@ds';
import { ApiErrorCode } from '../../../../onolys/web/src/api/errorCodes';
import { ApiError, type EvalApi, type RunSummary } from '../api';
import { DELETE_OBSERVATION_MS, POLL_MS, TERMINAL_RUN_STATES } from '../constants';
import { apiKey, runDirectoryKey, type RunDirectory } from '../queries';
import { withRequestDeadline } from '../requestDeadline';
import { errorMessage } from '../ui/errorMessage';
import { runName } from './RunStatus';

type DeletionState = Pick<RunSummary, 'status' | 'delete_error'>;

/** Poll until a requested deletion removes the run or reports its final failure. */
export function isDeleting(run: DeletionState): boolean {
  return run.status === 'deleting' && !run.delete_error;
}

/** Owners can delete finished runs and retry a deletion that exhausted its attempts. */
export function canDeleteRun(run: Pick<RunSummary, 'can_manage'> & DeletionState): boolean {
  return run.can_manage && (TERMINAL_RUN_STATES.some(status => status === run.status) || (run.status === 'deleting' && Boolean(run.delete_error)));
}

type Issue = { run: RunSummary; kind: 'failed' | 'unconfirmed'; message: string };
type Report = { total: number; completed: number; issues: Issue[] };

/** Wait between status checks and clear the delay immediately if observation stops. */
function waitForNextCheck(signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    signal.throwIfAborted();
    const timer = setTimeout(() => { signal.removeEventListener('abort', abort); resolve(); }, POLL_MS);
    const abort = () => { clearTimeout(timer); reject(signal.reason); };
    signal.addEventListener('abort', abort, { once: true });
  });
}

/** A refusal before work starts can be retried without first checking for completed deletion. */
function rejectedDelete(error: unknown): boolean {
  return error instanceof ApiError && (
    (error.status >= 400 && error.status < 500 && error.status !== 404) || error.code === ApiErrorCode.DEADLINE_EXCEEDED
  );
}

/** Observe an acknowledged or uncertain deletion request until the run is absent or reports failure. */
async function deleteAndObserve(api: EvalApi, run: RunSummary, observeOnly: boolean, signal: AbortSignal): Promise<Issue | null> {
  let started = false;
  if (!observeOnly) {
    try {
      await api.deleteRun(run.run_id, signal);
      started = true;
    } catch (error) {
      signal.throwIfAborted();
      if (rejectedDelete(error)) return { run, kind: 'failed', message: errorMessage(error) };
    }
  }
  try {
    return await withRequestDeadline(async observation => {
      for (;;) {
        try {
          const detail = await api.run(run.run_id, observation);
          if (detail.status === 'deleting') {
            if (detail.delete_error) return { run, kind: 'failed', message: 'Deletion failed. Please retry.' };
            started = true;
          }
        } catch (error) {
          observation.throwIfAborted();
          if (error instanceof ApiError && error.status === 404) return null;
        }
        await waitForNextCheck(observation);
      }
    }, { signal, timeoutMs: DELETE_OBSERVATION_MS });
  } catch {
    signal.throwIfAborted();
    return { run, kind: 'unconfirmed', message: started
      ? 'Deletion is still processing. Check its status again or reopen History.'
      : 'Could not confirm deletion. Check its status again or reopen History.' };
  }
}

/** Confirm a deletion and report only runs that are verified absent. */
export function DeleteRunsDialog({ api, runs, onClose, onDeleted, returnFocus }: {
  api: EvalApi; runs: RunSummary[] | null; onClose: () => void;
  onDeleted: (runIds: string[]) => void; returnFocus: RefObject<HTMLElement | null>;
}) {
  const queryClient = useQueryClient();
  const operation = useRef<AbortController | null>(null);
  useEffect(() => () => operation.current?.abort(), []);
  const [pending, setPending] = useState(false);
  const [report, setReport] = useState<Report | null>(null);
  const failures = report?.issues.filter(issue => issue.kind === 'failed');
  const observeOnly = Boolean(report && !failures?.length);
  const targets = report ? (observeOnly ? report.issues : failures ?? []).map(issue => issue.run) : runs ?? [];
  const close = () => { if (!operation.current) { setReport(null); onClose(); } };
  const confirm = async () => {
    if (!targets.length || operation.current) return;
    const controller = new AbortController();
    operation.current = controller;
    setPending(true);
    const { signal } = controller;
    try {
      const results = await Promise.all(targets.map(run => deleteAndObserve(api, run, observeOnly, signal)));
      if (signal.aborted) return;
      const deleted = targets.filter((_, index) => results[index] === null).map(run => run.run_id);
      const issues = results.filter(issue => issue !== null);
      if (report && !observeOnly) issues.push(...report.issues.filter(issue => issue.kind === 'unconfirmed'));
      const directoryKey = runDirectoryKey(api);
      if (deleted.length) {
        await queryClient.cancelQueries({ queryKey: directoryKey });
        const removed = new Set(deleted);
        queryClient.setQueryData<RunDirectory>(directoryKey, current => current && { ...current, runs: current.runs.filter(run => !removed.has(run.run_id)) });
      }
      void queryClient.invalidateQueries({ queryKey: directoryKey });
      for (const run of targets) void queryClient.invalidateQueries({ queryKey: ['run', apiKey(api), run.run_id] });
      if (signal.aborted) return;
      if (deleted.length) onDeleted(deleted);
      if (issues.length) {
        setReport({ total: report?.total ?? targets.length, completed: (report?.completed ?? 0) + deleted.length, issues });
      } else {
        setReport(null);
        onClose();
      }
    } catch (error) {
      if (!signal.aborted) throw error;
    } finally {
      operation.current = null;
      if (!signal.aborted) setPending(false);
    }
  };
  const reports = targets.reduce((sum, run) => sum + run.done_units, 0);
  const units = targets.reduce((sum, run) => sum + run.total_units, 0);
  const title = observeOnly ? 'Check deletion status?' : targets.length === 1 ? `Delete run ${runName(targets[0])}?` : `Delete ${targets.length} runs?`;
  return <ConfirmDialog open={runs !== null} busy={pending} title={title}
    description={observeOnly ? 'Check whether the requested runs have been deleted.' : `This permanently deletes ${units} units and ${reports} saved reports. Datasets, gold and sessions stay.`}
    confirmLabel={observeOnly ? 'Check status' : report ? 'Retry delete' : 'Delete'} cancelLabel={report ? 'Close' : 'Cancel'} onConfirm={() => void confirm()} onCancel={close} onClosed={() => returnFocus.current?.focus()}>
    {pending && <p role="status">Waiting for deletion to finish…</p>}
    {report && !pending && <div role="alert">
      {report.completed > 0 && <p>Deleted {report.completed} of {report.total}.</p>}
      <ul>{report.issues.map(({ run, message }) => <li key={run.run_id}>{runName(run)}: {message}</li>)}</ul>
    </div>}
  </ConfirmDialog>;
}
