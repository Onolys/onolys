import { useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Button } from '@ds';
import { ApiError } from '../api';
import type { EvalApi, RunDetail, RunSummary } from '../api';
import { useEvalNavigate } from '../compare/CompareLink';
import { isActiveStatus, pollBackoff } from '../constants';
import { apiKey } from '../queries';
import { errorMessage } from '../ui/errorMessage';
import { CancelRunDialog, mergeRunStatus } from './CancelRunDialog';
import { DeleteRunsDialog, isDeleting } from './DeleteRunsDialog';
import { RunConfigDialog } from './RunConfigDialog';
import { RunHeader } from './RunHeader';
import { RunStatusChips } from './RunStatusChips';
import { AlertsStrip } from './AlertsStrip';
import { UnitTable } from './UnitTable';
import { UsageTiles } from './UsageTiles';
import { useRerun } from './useRerun';
import './run.css';

const /** Refresh active work and deletion in progress. */ canRefreshRun = (run: RunSummary) => isActiveStatus(run.status) || isDeleting(run);

/** Refresh active runs and pending deletion, keeping the last results visible during temporary failures. */
export function RunView({ api, runId, onOpen }: { api: EvalApi; runId: string; onOpen?: (id: string) => void }) {
  const evalNavigate = useEvalNavigate();
  const rerun = useRerun(api, onOpen ?? (id => evalNavigate({ view: 'run', run: id })));
  const queryClient = useQueryClient();
  const failures = useRef(0);
  const [retryingStatus, setRetryingStatus] = useState<string | null>(null);
  const [toCancel, setToCancel] = useState<RunSummary | null>(null);
  const cancelTrigger = useRef<HTMLElement | null>(null);
  const [toDelete, setToDelete] = useState<RunSummary | null>(null);
  const deleteTrigger = useRef<HTMLElement | null>(null);
  const [configuration, setConfiguration] = useState<RunSummary | null>(null);
  const configTrigger = useRef<HTMLElement | null>(null);
  const queryKey = ['run', apiKey(api), runId];
  // A 404 is terminal. Each status retry is one bounded request, with slower polling after a failure.
  const query = useQuery({
    queryKey,
    queryFn: async ({ signal }) => {
      const value = await api.run(runId, signal).catch(error => {
        if (!signal.aborted) failures.current++;
        throw error;
      });
      if (!signal.aborted) failures.current = 0;
      const previous = queryClient.getQueryData<RunDetail>(queryKey);
      return previous ? mergeRunStatus(previous, value) : value;
    },
    refetchInterval: ({ state: { data, error } }) => {
      if ((error instanceof ApiError && error.status === 404) || (data && !canRefreshRun(data))) return false;
      return pollBackoff(Math.max(0, failures.current - 1));
    },
    refetchIntervalInBackground: true,
    gcTime: 0,
  });
  const missing = query.error instanceof ApiError && query.error.status === 404;
  const run = missing ? undefined : query.data;
  const error = retryingStatus ?? (query.error ? errorMessage(query.error) : '');
  const retryStatus = async () => {
    setRetryingStatus(error);
    try { await query.refetch(); }
    finally { setRetryingStatus(null); }
  };
  return <section className="run-detail">{error && <div role="alert">{error}{run && canRefreshRun(run) && ' Still trying to refresh.'}<Button type="button" size="sm" pending={retryingStatus !== null || query.isFetching} onClick={() => void retryStatus()}>Retry run status</Button></div>}
    {rerun.error && <p role="alert">{rerun.error}</p>}
    {!run ? (!error && <><h1>Run - {runId}</h1><p role="status">Loading run…</p></>) : <>
      <RunHeader run={run} onRerun={rerun.rerun} rerunPending={rerun.pending}
        onConfig={(value, trigger) => { configTrigger.current = trigger; setConfiguration(value); }}
        onCancel={(value, trigger) => { cancelTrigger.current = trigger; setToCancel(value); }}
        onDelete={(value, trigger) => { deleteTrigger.current = trigger; setToDelete(value); }}><RunStatusChips run={run} /></RunHeader>
      <UsageTiles run={run} />
      <AlertsStrip run={run} />
      <UnitTable api={api} runId={runId} run={run} />
    </>}<CancelRunDialog api={api} run={toCancel} returnFocus={cancelTrigger} onClose={() => setToCancel(null)} onUpdated={fresh => queryClient.setQueryData(queryKey, fresh)} /><DeleteRunsDialog api={api} runs={toDelete && [toDelete]} returnFocus={deleteTrigger} onClose={() => setToDelete(null)} onDeleted={() => { queryClient.removeQueries({ queryKey }); evalNavigate({ view: 'history' }); }} /><RunConfigDialog returnFocus={configTrigger} run={configuration} onClose={() => setConfiguration(null)} />
  </section>;
}
