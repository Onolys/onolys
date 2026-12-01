import { useEffect, useId, useRef, useState, type SyntheticEvent } from 'react';
import { useInfiniteQuery, useQuery, useQueryClient, type InfiniteData } from '@tanstack/react-query';
import { Badge, Button, Checkbox, NOTE, ConfirmDialog, formatDate, DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger, Input, SlowStartNotice, Tooltip, TooltipContent, TooltipProvider, TooltipTrigger, DataTable, type Column } from '@ds';
import { ApiError } from './api';
import { CancelRunDialog, CancellationNote, canCancelRun, isActiveRun, mergeRunStatus } from './CancelRunDialog';
import { PartialBadge, partialStatusText } from './RunStatus';
import { RunConfigDialog, savedConfiguration } from './RunConfigDialog';
import './runs.css';
import { EvalLink, useEvalNavigate } from './compare/CompareLink';
import { apiKey } from './queries';
import { engineVersionLabel } from './run/engineVersion';
import { RunHeader } from './run/RunHeader';
import { UnitTable } from './run/UnitTable';
import { RunStatusChips } from './run/RunStatusChips';
import { formatEstimatedCost, UsageTiles } from './run/UsageTiles';
import { AlertsStrip } from './run/AlertsStrip';
import { COMPARABLE_RUN_STATES, MAX_COMPARE_COMBOS, MAX_POLL_MS, POLL_MS, TERMINAL_RUN_STATES, isActiveStatus } from './constants';
import { errorMessage } from './ui/errorMessage';
import type { EvalApi, RunDetail, RunSummary } from './api';

const terminal = (status: string) => !isActiveStatus(status);
const deletable = (status: string) => TERMINAL_RUN_STATES.some(value => value === status);
const statusLabel = (run: RunSummary, cancelRequested = false) => cancelRequested && !terminal(run.status) ? 'cancelling' : partialStatusText(run) ?? (run.status === 'cancelled' ? (run.done_units > 0 ? 'Cancelled' : 'Cancelled — no units completed') : run.status);
const localDate = (iso: string) => {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? '' : `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
};
const pollBackoff = (failures: number) => Math.min(POLL_MS * 2 ** failures, MAX_POLL_MS);
const inputName = (run: RunSummary) => 'dataset_id' in run.input ? run.input.dataset_id : run.input.upload_id;

const runName = (run: RunSummary) => run.name || inputName(run);
const hasResults = (run: RunSummary) => COMPARABLE_RUN_STATES.includes(run.status) && run.done_units > 0;

function useRerun(api: EvalApi, onOpen: (id: string) => void) {
  const lock = useRef(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const rerun = async (run: RunSummary) => {
    if (lock.current) return;
    lock.current = true;
    setPending(true);
    setError('');
    try {
      const created = await api.rerun(run.run_id);
      onOpen(created.run_id);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      lock.current = false;
      setPending(false);
    }
  };
  return { rerun, pending, error };
}

function RunActions({ run, onOpen, onRerun, rerunPending, onDelete, onCancel }: {
  run: RunSummary; onOpen: (id: string) => void;
  onRerun: (run: RunSummary) => void; rerunPending: boolean; onDelete: (run: RunSummary, trigger: HTMLElement | null) => void;
  onCancel: (run: RunSummary, trigger: HTMLElement | null) => void;
}) {
  const trigger = useRef<HTMLButtonElement>(null);
  const openingDialog = useRef(false);
  const open = hasResults(run);
  return <span className="history-actions">
    <EvalLink state={open ? { view: 'compare', runs: [run.run_id] } : { view: 'run', run: run.run_id }}>Open</EvalLink>
    <DropdownMenu>
      <DropdownMenuTrigger asChild><Button ref={trigger} variant="ghost" size="icon" aria-label={`Actions for ${runName(run)}`}>⋮</Button></DropdownMenuTrigger>
      <DropdownMenuContent align="end" onCloseAutoFocus={event => {
        if (openingDialog.current) { event.preventDefault(); openingDialog.current = false; }
      }}>
        {run.can_manage === true && <DropdownMenuItem disabled={rerunPending || run.status === 'deleting'} onSelect={() => onRerun(run)}>Re-run</DropdownMenuItem>}
        {run.can_manage === true && canCancelRun(run) && <DropdownMenuItem onSelect={() => { openingDialog.current = true; onCancel(run, trigger.current); }}>Cancel run</DropdownMenuItem>}
        {run.can_manage === true && deletable(run.status) && <DropdownMenuItem onSelect={() => { openingDialog.current = true; onDelete(run, trigger.current); }}>Delete</DropdownMenuItem>}
        <DropdownMenuItem onSelect={() => onOpen(run.run_id)}>Details</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  </span>;
}

function HistoryStatus({ run }: { run: RunSummary }) {
  return <>
    {run.status === 'partial' ? <PartialBadge run={run} short /> : <Badge variant="outline">{statusLabel(run, Boolean(run.cancel_requested))}</Badge>}
    {isActiveRun(run) && <span className="block text-sm text-muted-foreground">{run.done_units} of {run.total_units} units done{run.running_units ? `, ${run.running_units} running` : ''}</span>}
    <CancellationNote run={run} />
  </>;
}

const historyColumns: Column<RunSummary>[] = [
  { key: 'date', header: 'Date', width: '11%', value: run => run.created_at, render: run => <time dateTime={run.created_at}>{formatDate(run.created_at, { time: true })}</time> },
  { key: 'dataset', header: 'Dataset', width: '9%', priority: 'low', value: inputName },
  { key: 'sessions', header: 'Sessions', width: '6%', value: run => run.session_count },
  { key: 'engine', header: 'Evaluation type', width: '11%', value: run => run.engine },
  { key: 'model', header: 'Model / tier', width: '11%', value: run => `${run.combo.model} / ${run.combo.tier}` },
  { key: 'settings', header: 'Settings', width: '9%', priority: 'low', value: run => `${run.combo.effort} · ${run.repeats} ${run.repeats === 1 ? 'repeat' : 'repeats'}` },
  { key: 'version', header: 'Engine version', width: '9%', priority: 'low', value: run => run.engine_version, render: run => <Tooltip>
    <TooltipTrigger type="button" className="flex-col items-start text-left">
      <span>{engineVersionLabel(run.engine_version)}</span><span className={NOTE}>{run.engine_git_sha.slice(0, 7)}</span>
    </TooltipTrigger>
    <TooltipContent className="max-w-[calc(100vw-2rem)] [overflow-wrap:anywhere]">{run.engine_git_sha}</TooltipContent>
  </Tooltip> },
  { key: 'status', header: 'Status', width: '8%', value: run => statusLabel(run, Boolean(run.cancel_requested)), render: run => <HistoryStatus run={run} /> },
  { key: 'failures', header: 'Failures', width: '5%', priority: 'low', value: run => run.failed_units },
  { key: 'cost', header: 'Cost', width: '6%', priority: 'low', value: run => run.cost_usd_est, render: run => formatEstimatedCost(run.cost_usd_est) },
];
const filterColumns = historyColumns.filter(column => column.key !== 'date');

export function RunView({ api, runId, onOpen }: { api: EvalApi; runId: string; onOpen?: (id: string) => void }) {
  const evalNavigate = useEvalNavigate();
  const rerun = useRerun(api, onOpen ?? (id => evalNavigate({ view: 'run', run: id })));
  const queryClient = useQueryClient();
  const [toCancel, setToCancel] = useState<RunSummary | null>(null);
  const cancelTrigger = useRef<HTMLElement | null>(null);
  const [configuration, setConfiguration] = useState<RunSummary | null>(null);
  const configTrigger = useRef<HTMLElement | null>(null);
  const queryKey = ['run', apiKey(api), runId];
  // Polls while the run is active. A 404 stops polling; any other failure backs off and keeps retrying.
  const query = useQuery({
    queryKey,
    queryFn: async ({ signal }) => {
      const value = await api.run(runId, signal);
      const previous = queryClient.getQueryData<RunDetail>(queryKey);
      return previous ? mergeRunStatus(previous, value) : value;
    },
    refetchInterval: current => current.state.status === 'error' || (current.state.data && terminal(current.state.data.status)) ? false : POLL_MS,
    refetchIntervalInBackground: true,
    retry: (_count, e) => !(e instanceof ApiError && e.status === 404),
    retryDelay: failures => pollBackoff(failures),
    gcTime: 0,
  });
  const run = query.data;
  const failure = query.error ?? query.failureReason;
  const error = failure ? errorMessage(failure) : '';
  const missing = query.error instanceof ApiError && query.error.status === 404;
  return <section className="run-detail">{error && <div role="alert">{error}{!missing && run && !terminal(run.status) && ' Still trying to refresh.'}<Button type="button" size="sm" onClick={() => void query.refetch()}>Retry run status</Button></div>}
    {rerun.error && <p role="alert">{rerun.error}</p>}
    {!run ? (!error && <><h1>Run - {runId}</h1><p role="status">Loading run…</p></>) : <>
      <RunHeader run={run} onRerun={rerun.rerun} rerunPending={rerun.pending}
        onConfig={(value, trigger) => { configTrigger.current = trigger; setConfiguration(value); }}
        onCancel={(value, trigger) => { cancelTrigger.current = trigger; setToCancel(value); }}><RunStatusChips run={run} /></RunHeader>
      <UsageTiles run={run} />
      <AlertsStrip run={run} />
      <UnitTable api={api} runId={runId} run={run} />
    </>}<CancelRunDialog api={api} run={toCancel} returnFocus={cancelTrigger} onClose={() => setToCancel(null)} onUpdated={fresh => queryClient.setQueryData(queryKey, fresh)} /><RunConfigDialog returnFocus={configTrigger} run={configuration} onClose={() => setConfiguration(null)} />
  </section>;
}
type RunsPage = Awaited<ReturnType<EvalApi['runs']>>;
export function History({ api, onOpen }: { api: EvalApi; onOpen?: (id: string) => void }) {
  const evalNavigate = useEvalNavigate();
  const open = onOpen ?? (id => evalNavigate({ view: 'run', run: id }));
  const rerun = useRerun(api, open);
  const queryClient = useQueryClient();
  const [query, setQuery] = useState('');
  const [filters, setFilters] = useState<Record<string, string>>({});
  const [from, setFrom] = useState(''), [to, setTo] = useState('');
  const [sorting, setSorting] = useState(false);
  const [selected, setSelected] = useState<string[]>([]);
  const [toCancel, setToCancel] = useState<RunSummary | null>(null);
  const cancelTrigger = useRef<HTMLElement | null>(null);
  const [toDelete, setToDelete] = useState<RunSummary | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState('');
  const deleteTrigger = useRef<HTMLElement | null>(null);
  const filterId = useId();
  const exhaustive = Boolean(query.trim() || from || to || sorting || Object.values(filters).some(Boolean));
  const listKey = ['runs', apiKey(api)];
  const list = useInfiniteQuery({
    queryKey: listKey,
    initialPageParam: undefined as string | undefined,
    queryFn: async ({ signal, pageParam }) => {
      const value = await api.runs(signal, pageParam);
      if (value.next_cursor && value.next_cursor === pageParam) throw new Error('History returned the same page cursor. Please retry.');
      return value;
    },
    getNextPageParam: last => last.next_cursor ?? undefined,
    gcTime: 0,
  });
  const runs = list.data && list.data.pages.flatMap(page => page.runs).filter((run, index, all) => all.findIndex(other => other.run_id === run.run_id) === index);
  const loading = list.isFetching;
  const patchRuns = (patch: (run: RunSummary) => RunSummary) => queryClient.setQueryData<InfiniteData<RunsPage, string | undefined>>(listKey, previous => previous && { ...previous, pages: previous.pages.map(page => ({ ...page, runs: page.runs.map(patch) })) });
  // Active runs refresh their status in place every POLL_MS. The first refresh waits one interval.
  const activeIds = JSON.stringify((runs ?? []).filter(isActiveRun).map(run => run.run_id));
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
  const fetchNext = list.fetchNextPage;
  // Search, filters and sorting must include the entire history, using summaries only.
  useEffect(() => {
    if (exhaustive && list.hasNextPage && !list.isFetching && !list.error) void fetchNext();
  }, [exhaustive, list.hasNextPage, list.isFetching, list.error, fetchNext]);
  const visible = (runs ?? []).filter(run => {
    const date = localDate(run.created_at);
    if ((from && date < from) || (to && date > to)) return false;
    if (filterColumns.some(column => filters[column.key] && !String(column.value(run) ?? '').toLocaleLowerCase().includes(filters[column.key].toLocaleLowerCase()))) return false;
    if (!query.trim()) return true;
    const haystack = `${JSON.stringify(savedConfiguration(run))} ${historyColumns.map(column => column.value(run)).join(' ')} ${formatDate(run.created_at, { time: true })}`;
    return haystack.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase());
  });
  const sessionHash = runs?.find(run => run.run_id === selected[0])?.session_set_hash;
  const differentSessions = (run: RunSummary) => sessionHash !== undefined && sessionHash !== run.session_set_hash;
  const selectDisabled = (run: RunSummary) => {
    if (!hasResults(run)) return 'No finished results';
    if (differentSessions(run)) return 'different sessions';
    if (selected.length >= MAX_COMPARE_COMBOS && !selected.includes(run.run_id)) return `Compare up to ${MAX_COMPARE_COMBOS} runs`;
    return undefined;
  };
  // DataTable owns sorting. Load the full history when a sortable header is activated.
  const startSorting = (event: SyntheticEvent) => {
    if (event.target instanceof Element && event.target.closest('th[aria-sort]')) setSorting(true);
  };
  const confirmDelete = async () => {
    if (!toDelete || deleting) return;
    setDeleting(true); setDeleteError('');
    try {
      await api.deleteRun(toDelete.run_id);
      const id = toDelete.run_id;
      patchRuns(run => run.run_id === id ? { ...run, status: 'deleting' } : run);
      setSelected(previous => previous.filter(runId => runId !== id));
      setToDelete(null);
    } catch (e) { setDeleteError(errorMessage(e)); }
    setDeleting(false);
  };
  const columns: Column<RunSummary>[] = [
    { key: 'select', header: 'Select', width: '5%', value: () => null, sortable: false, render: run => {
      const reason = selectDisabled(run);
      return <Checkbox aria-label={`Select ${runName(run)}`} checked={selected.includes(run.run_id)}
        className="history-select" aria-disabled={Boolean(reason)} data-different-sessions={differentSessions(run) || undefined} title={reason} onCheckedChange={checked => {
          if (reason) return;
          setSelected(previous => checked ? [...previous, run.run_id] : previous.filter(id => id !== run.run_id));
        }} />;
    } },
    ...historyColumns.map(column => column.key === 'dataset' ? {
      ...column, render: (run: RunSummary) => <EvalLink state={{ run: run.run_id, view: 'run' }}>{inputName(run)}</EvalLink>,
    } : column),
    { key: 'actions', header: 'Actions', width: '10%', value: () => null, sortable: false, render: run =>
      <RunActions run={run} onOpen={open} onRerun={rerun.rerun} rerunPending={rerun.pending}
        onCancel={(saved, trigger) => { cancelTrigger.current = trigger; setToCancel(saved); }}
        onDelete={(target, trigger) => { deleteTrigger.current = trigger; setDeleteError(''); setToDelete(target); }} /> },
  ];
  return <section className="history"><h1>History</h1>
    <label htmlFor={`${filterId}-search`} className="history-search">Search history<Input id={`${filterId}-search`} type="search" value={query} onChange={event => setQuery(event.target.value)} placeholder="Search saved settings, names, descriptions…" /></label>
    <fieldset className="history-filters"><legend>Filter history</legend>
      <label htmlFor={`${filterId}-from`}>Date from<Input id={`${filterId}-from`} type="date" value={from} onChange={event => setFrom(event.target.value)} /></label><label htmlFor={`${filterId}-to`}>Date to<Input id={`${filterId}-to`} type="date" value={to} onChange={event => setTo(event.target.value)} /></label>
      {filterColumns.map(({ key, header }) => <label key={key} htmlFor={`${filterId}-${key}`}>{header}<Input id={`${filterId}-${key}`} aria-label={`Filter ${header}`} value={filters[key] ?? ''} onChange={event => setFilters(previous => ({ ...previous, [key]: event.target.value }))} /></label>)}
    </fieldset>
    {error && <div role="alert">{error}{exhaustive && ' Results are incomplete until history finishes loading.'}<Button disabled={loading} onClick={() => { if (list.error) void (list.isFetchNextPageError ? list.fetchNextPage() : list.refetch()); if (poll.error) void poll.refetch(); }}>Retry history</Button></div>}
    {rerun.error && <p role="alert">{rerun.error}</p>}
    {runs && runs.length === 0 ? <p>No saved runs yet.</p> : runs && <>
      <div className="history-compare">
        <Button type="button" disabled={!selected.length} onClick={() => evalNavigate({ view: 'compare', runs: selected })}>Compare</Button>
        <span className={NOTE} aria-live="polite">{selected.length} selected</span>
      </div>
      <div onClickCapture={startSorting} onKeyDownCapture={event => {
        if (event.key === 'Enter' || event.key === ' ') startSorting(event);
      }}>
        <TooltipProvider><DataTable rows={visible} columns={columns} rowKey={run => run.run_id} ariaLabel="Run history"
          searchThreshold={Infinity} empty="No runs match these filters." /></TooltipProvider>
      </div>
    </>}
    {loading && <p role="status">{exhaustive ? 'Loading full history for search, filters and sorting…' : 'Loading history…'}</p>}<SlowStartNotice pending={loading && !error && !runs?.length} />
    {list.hasNextPage && !error && <Button disabled={loading} onClick={() => void list.fetchNextPage()}>Load more</Button>}
    {exhaustive && !loading && !list.hasNextPage && !error && <p role="status">All {runs?.length ?? 0} saved runs searched.</p>}
    <CancelRunDialog api={api} run={toCancel} returnFocus={cancelTrigger} onClose={() => setToCancel(null)} onUpdated={fresh => patchRuns(old => old.run_id === fresh.run_id ? fresh : old)} />
    <ConfirmDialog open={toDelete !== null} busy={deleting} title={`Delete run ${toDelete?.name || (toDelete ? inputName(toDelete) : '')}?`}
      description={toDelete && `${toDelete.total_units} units, ${toDelete.done_units} saved reports (each is one output file); datasets, gold and sessions stay. This cannot be undone.`}
      confirmLabel="Delete" onConfirm={() => void confirmDelete()} onCancel={() => setToDelete(null)} onClosed={() => deleteTrigger.current?.focus()}>
      {deleteError && <div role="alert">{deleteError}</div>}
    </ConfirmDialog>
  </section>;
}
