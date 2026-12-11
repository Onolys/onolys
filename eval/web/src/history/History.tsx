import { useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Badge, Button, Checkbox, DataTable, LINK, NOTE, SearchFilterBar, SlowStartNotice, useSearchFilter, type Column, type FilterColumn } from '@ds';
import { CancellationNote, isActiveRun, mergeRunStatus } from '../run/CancelRunDialog';
import { canCompareRun, inputName, PartialBadge, partialStatusText, runName } from '../run/RunStatus';
import { canDeleteRun, DeleteRunsDialog, isDeleting } from '../run/DeleteRunsDialog';
import { savedConfiguration } from '../run/RunConfigDialog';
import './history.css';
import { EvalLink, useEvalNavigate } from '../compare/CompareLink';
import { apiKey, runDirectoryKey, type RunDirectory } from '../queries';
import { engineVersionLabel } from '../run/engineVersion';
import { MAX_COMPARE_COMBOS, POLL_MS, isActiveStatus } from '../constants';
import { errorMessage } from '../ui/errorMessage';
import type { EvalApi, RunSummary } from '../api';
import { isDetection } from '../tasks';

/** Show a deletion’s outcome or the current progress of evaluation work. */
function statusLabel(run: RunSummary): string {
  if (run.status === 'deleting') return run.delete_error ? 'Deletion failed' : 'Deleting';
  if (run.cancel_requested && isActiveStatus(run.status)) return 'cancelling';
  if (run.status === 'cancelled') return run.done_units > 0 ? 'Cancelled' : 'Cancelled — no units completed';
  return partialStatusText(run) ?? run.status;
}

/** Show the run’s saved protocol version and give non-versioned runs a filterable label. */
function engineLabel(run: RunSummary): string {
  if (isDetection(run.task)) return 'Clinician detection';
  return run.protocol_version ? `MITI ${run.protocol_version}` : 'Unknown version';
}

const MY_RUNS = 'my-runs';
const UNKNOWN_USER = 'unknown-user';

/** Group the caller’s runs by ownership and all other runs by their opaque creator key. */
function userKey(run: RunSummary): string {
  return run.can_manage ? MY_RUNS : run.creator_key ?? UNKNOWN_USER;
}

/** Disambiguate matching display names without revealing any creator keys. */
function userLabels(runs: readonly RunSummary[]) {
  const keysByName = new Map<string, Set<string>>();
  for (const run of runs) {
    if (run.can_manage) continue;
    const name = run.created_by ?? 'Unknown user';
    const keys = keysByName.get(name) ?? new Set<string>();
    keys.add(userKey(run));
    keysByName.set(name, keys);
  }
  const labels = new Map([[MY_RUNS, 'My runs']]);
  for (const [name, keys] of keysByName) {
    [...keys].sort().forEach((key, index) => labels.set(key, keys.size > 1 || name === 'My runs' ? `${name} (${index + 1})` : name));
  }
  return labels;
}

/** Show completed and running unit counts alongside the badge while work is active. */
function HistoryStatus({ run }: { run: RunSummary }) {
  return <>
    {run.status === 'partial' ? <PartialBadge run={run} short /> : <Badge variant="outline">{statusLabel(run)}</Badge>}
    {isActiveRun(run) && <span className="block text-sm text-muted-foreground">{run.done_units} of {run.total_units} units done{run.running_units ? `, ${run.running_units} running` : ''}</span>}
    <CancellationNote run={run} />
  </>;
}

/** Render the History fields and give the Dataset cell the link to its run. */
function dataColumns(users: ReadonlyMap<string, string>, onOpen?: (id: string) => void): Column<RunSummary>[] {
  return [
    { key: 'dataset', header: 'Dataset', width: '16%', value: inputName, render: run => <EvalLink className={`${LINK} history-dataset`} state={{ view: 'run', run: run.run_id }}
      onClick={onOpen ? event => { if (!event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) { event.preventDefault(); onOpen(run.run_id); } } : undefined}>
      {inputName(run)}
    </EvalLink> },
    { key: 'engine', header: 'Engine', width: '10%', value: engineLabel },
    { key: 'version', header: 'Engine version', width: '11%', value: run => engineVersionLabel(run.engine_version), render: run => <span className="flex flex-col" title={run.engine_git_sha}>
      <span>{engineVersionLabel(run.engine_version)}</span><span className={NOTE}>{run.engine_git_sha.slice(0, 7)}</span>
    </span> },
    { key: 'eval', header: 'Eval Type', width: '12%', value: run => run.engine },
    { key: 'model', header: 'Model', width: '12%', value: run => run.combo.model },
    { key: 'tier', header: 'Tier', width: '7%', value: run => run.combo.tier },
    { key: 'effort', header: 'Effort', width: '7%', value: run => run.combo.effort },
    { key: 'status', header: 'Status', width: '12%', value: run => statusLabel(run), render: run => <HistoryStatus run={run} /> },
    { key: 'user', header: 'User', width: '9%', value: run => run.can_manage ? run.created_by ?? 'My runs' : users.get(userKey(run)) },
  ];
}

/** Load the complete run directory, refresh active rows and offer selection for compare and delete. */
export function History({ api, onOpen }: { api: EvalApi; onOpen?: (id: string) => void }) {
  const evalNavigate = useEvalNavigate();
  const queryClient = useQueryClient();
  const [retrying, setRetrying] = useState(false);
  const [selected, setSelected] = useState<string[]>([]);
  const [toDelete, setToDelete] = useState<RunSummary[] | null>(null);
  const deleteTrigger = useRef<HTMLElement | null>(null);
  const listKey = runDirectoryKey(api);
  const list = useQuery({
    queryKey: listKey,
    queryFn: ({ signal }) => api.runs(signal),
    refetchInterval: current => current.state.data?.runs.some(isDeleting) ? POLL_MS : false,
    refetchIntervalInBackground: true,
    gcTime: 0,
  });
  const runs = list.data?.runs ?? [];
  const users = userLabels(runs);
  const historyColumns = dataColumns(users, onOpen);
  const patchRuns = (patch: (run: RunSummary) => RunSummary) => queryClient.setQueryData<RunDirectory>(listKey, previous => previous && { runs: previous.runs.map(patch) });
  // Run details reflect live counts and can restart a stalled worker. The first refresh waits one interval.
  const activeIds = JSON.stringify(runs.filter(isActiveRun).map(run => run.run_id));
  const poll = useQuery({
    queryKey: ['runs-status', apiKey(api), activeIds],
    queryFn: async ({ signal }) => {
      const ids = JSON.parse(activeIds) as string[];
      const results = await Promise.allSettled(ids.map(async id => {
        const fresh = await api.run(id, signal);
        if (!signal.aborted) patchRuns(old => old.run_id === id ? mergeRunStatus(old, fresh) : old);
      }));
      const failed = results.find(result => result.status === 'rejected');
      if (failed) throw failed.reason;
      return null;
    },
    enabled: activeIds !== '[]',
    initialData: null,
    staleTime: Infinity,
    refetchInterval: POLL_MS,
    refetchIntervalInBackground: true,
    gcTime: 0,
  });
  const failure = list.error ?? poll.error;
  const error = failure ? errorMessage(failure) : '';
  const retryHistory = async () => {
    setRetrying(true);
    try { await Promise.all([list.error && list.refetch(), poll.error && poll.refetch()]); }
    finally { setRetrying(false); }
  };
  const filterColumns: FilterColumn<RunSummary>[] = historyColumns.map(column => {
    const base = { key: column.key, label: column.header, value: column.value };
    if (column.key === 'status') return { ...base, value: run => run.status === 'deleting' ? statusLabel(run) : run.status };
    if (column.key === 'user') return { ...base, value: userKey, options: [...users.keys()], formatOption: key => users.get(key) ?? 'Unknown user' };
    return base;
  });
  const { query, setQuery, filterSpecs, visible } = useSearchFilter(runs, historyColumns, filterColumns, run => JSON.stringify(savedConfiguration(run)), { initialSelections: { user: [MY_RUNS] } });
  // A run can be ticked when it can be compared or deleted. Compare and Delete then check the whole selection.
  const selectDisabled = (run: RunSummary) => canCompareRun(run) || canDeleteRun(run) ? undefined : isDeleting(run) ? 'Deletion in progress' : 'No finished results';
  const selectedRuns = runs.filter(run => selected.includes(run.run_id));
  const selectedRunIds = new Set(selectedRuns.map(run => run.run_id));
  const selection = selected.filter(id => selectedRunIds.has(id));
  const compareReason = !selectedRuns.length ? 'Select runs to compare'
    : !selectedRuns.every(canCompareRun) ? 'Some selected runs have no finished results'
    : selectedRuns.length > MAX_COMPARE_COMBOS ? `Compare up to ${MAX_COMPARE_COMBOS} runs` : undefined;
  const deleteReason = !selectedRuns.length ? 'Select runs to delete' : !selectedRuns.every(canDeleteRun) ? 'Only your finished runs can be deleted' : undefined;
  const columns: Column<RunSummary>[] = [
    { key: 'select', header: '', srHeader: 'Select', width: '4%', compact: true, value: () => null, sortable: false, render: run => {
      const checked = selected.includes(run.run_id);
      const reason = checked ? undefined : selectDisabled(run);
      return <Checkbox aria-label={`Select ${runName(run)}`} checked={checked}
        className="history-select size-5 min-h-5 min-w-5" aria-disabled={Boolean(reason)} title={reason} onCheckedChange={checked => {
          if (checked && selectDisabled(run)) return;
          setSelected(previous => checked ? [...previous, run.run_id] : previous.filter(id => id !== run.run_id));
        }} />;
    } },
    ...historyColumns,
  ];
  return <section className="history"><h1>History</h1>
    <SearchFilterBar label="Search history" placeholder="Search saved settings, names, descriptions…" query={query} onSearch={setQuery} filters={filterSpecs} />
    {(error || retrying) && <div role="alert">{error}<Button pending={retrying} disabled={list.isFetching || poll.isFetching} onClick={() => void retryHistory()}>Retry history</Button></div>}
    {list.data && <>
      {runs.length > 0 && <div className="history-compare">
        <Button type="button" disabled={Boolean(compareReason)} title={compareReason} aria-describedby={compareReason ? 'history-compare-reason' : undefined} onClick={() => evalNavigate({ view: 'compare', runs: selection })}>Compare</Button>
        {compareReason && <span id="history-compare-reason" className="text-xs text-muted-foreground">{compareReason}</span>}
        <Button type="button" variant="outline" disabled={Boolean(deleteReason)} title={deleteReason} aria-describedby={deleteReason ? 'history-delete-reason' : undefined} onClick={event => { deleteTrigger.current = event.currentTarget; setToDelete(selectedRuns); }}>Delete</Button>
        {deleteReason && <span id="history-delete-reason" className="text-xs text-muted-foreground">{deleteReason}</span>}
        <span className={NOTE} aria-live="polite">{selection.length} selected</span>
      </div>}
      <DataTable resizable searchThreshold={Infinity} rows={visible} columns={columns} rowKey={run => run.run_id} ariaLabel="Run history"
        empty={runs.length ? "No runs match these filters." : "No saved runs yet."} footer={<span aria-live="polite">{visible.length} {visible.length === 1 ? 'run' : 'runs'}</span>} />
    </>}
    {list.isPending && !error && <p role="status">Loading history…</p>}<SlowStartNotice pending={list.isPending && !error} />
    <DeleteRunsDialog api={api} runs={toDelete} returnFocus={deleteTrigger} onClose={() => setToDelete(null)} onDeleted={ids => setSelected(previous => previous.filter(id => !ids.includes(id)))} />
  </section>;
}
