import { useRef, useState, type RefObject } from 'react';
import { Button, ConfirmDialog } from '@ds';
import { isActiveStatus } from '../constants';
import { ApiError, type EvalApi, type RunDetail, type RunSummary } from '../api';

export const /** Check whether the run's backend status is still eligible for polling. */ isActiveRun = (run: Pick<RunSummary, 'status'>) => isActiveStatus(run.status);
export const /** Offer the cancel action while work is active and no cancellation has been requested. */ canCancelRun = (run: RunSummary) => isActiveRun(run) && !run.cancel_requested;
export const CANCELLATION_NOTE = 'Cancelled — runs already in progress will finish; no new runs start.';
/** Preserve a successful request while an older status read catches up. */
export function mergeRunStatus<T extends RunSummary>(previous: Pick<RunSummary, 'cancel_requested'>, fresh: T): T {
  return { ...fresh, cancel_requested: isActiveRun(fresh) && Boolean(previous.cancel_requested || fresh.cancel_requested) };
}
/** Explain what happens to in-progress work while a cancellation request is pending. */
export function CancellationNote({ run }: { run: RunSummary }) {
  return run.cancel_requested && isActiveRun(run) ? <span className="block">{CANCELLATION_NOTE}</span> : null;
}
/** Confirm the stop request, then refresh status even if the run has already reached a conflicting state. */
export function CancelRunDialog({ api, run, onClose, onUpdated, returnFocus }: {
  api: EvalApi; run: RunSummary | null; onClose: () => void;
  onUpdated: (run: RunDetail) => void; returnFocus: RefObject<HTMLElement | null>;
}) {
  const lock = useRef(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const close = () => { if (!lock.current) { setError(''); onClose(); } };
  const confirm = async () => {
    if (!run || lock.current) return;
    lock.current = true; setPending(true); setError('');
    try {
      let requested = false;
      try { const reply = await api.cancel(run.run_id); requested = isActiveRun(reply); }
      catch (e) { if (!(e instanceof ApiError && e.status === 409)) throw e; }
      const fresh = await api.run(run.run_id);
      onUpdated(mergeRunStatus({ cancel_requested: requested }, fresh));
      onClose();
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not cancel run. Please try again.'); }
    finally { lock.current = false; setPending(false); }
  };
  return <ConfirmDialog open={run !== null} busy={pending} title="Stop this eval run?"
    description="Runs already finished are kept and can be compared. Runs already in progress will finish; no new runs start."
    confirmLabel="Cancel run" cancelLabel="Keep running" confirmVariant="default"
    onConfirm={() => void confirm()} onCancel={close} onClosed={() => returnFocus.current?.focus()}>
    {pending && <p role="status">cancelling</p>}
    {error && <div role="alert">{error}<Button disabled={pending} onClick={() => void confirm()}>Retry</Button></div>}
  </ConfirmDialog>;
}
