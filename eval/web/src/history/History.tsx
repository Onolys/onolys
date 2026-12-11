import { useEffect, useRef, useState } from 'react';
import { useInfiniteQuery, useQuery, useQueryClient, type InfiniteData } from '@tanstack/react-query';
import { Badge, Button, Checkbox, DataTable, NOTE, SearchFilterBar, SlowStartNotice, useSearchFilter, type Column, type FilterColumn } from '@ds';
import { CancellationNote, isActiveRun, mergeRunStatus } from '../run/CancelRunDialog';
import { canCompareRun, inputName, PartialBadge, partialStatusText, runName } from '../run/RunStatus';
import { canDeleteRun, DeleteRunsDialog } from '../run/DeleteRunsDialog';
import { savedConfiguration } from '../run/RunConfigDialog';
import './history.css';
import { useEvalNavigate } from '../compare/CompareLink';
import { apiKey, evalOptionsQuery } from '../queries';
import { engineVersionLabel } from '../run/engineVersion';
import { MAX_COMPARE_COMBOS, POLL_MS, isActiveStatus } from '../constants';
import { errorMessage } from '../ui/errorMessage';
import type { EvalApi, Options, RunSummary } from '../api';

const /** Show cancellation in progress, partial completion or whether a cancelled run produced any units. */ statusLabel = (run: RunSummary, cancelRequested = false) => cancelRequested && isActiveStatus(run.status) ? 'cancelling' : partialStatusText(run) ?? (run.status === 'cancelled' ? (run.done_units > 0 ? 'Cancelled' : 'Cancelled — no units completed') : run.status);
/** Name the engine as its protocol family and version from the catalog (for example "MITI 4.2.1"), or blank when the catalog has no protocol version for it, as for clinician detection. */
function engineLabel(run: RunSummary, engines: Options['engines']): string {
  const version = engines.find(engine => engine.id === run.engine)?.version;
  return version ? `${run.engine.split('-')[0].toUpperCase()} ${version}` : '';
}

/** Show completed and running unit counts alongside the badge while work is active. */
function HistoryStatus({ run }: { run: RunSummary }) {
  return <>
    {run.status === 'partial' ? <PartialBadge run={run} short /> : <Badge variant="outline">{statusLabel(run, Boolean(run.cancel_requested))}</Badge>}
    {isActiveRun(run) && <span className="block text-sm text-muted-foreground">{run.done_units} of {run.total_units} units done{run.running_units ? `, ${run.running_units} running` : ''}</span>}
    <CancellationNote run={run} />
  </>;
}

/** The data columns after the select box, in display order. Each value also feeds the filter and search of the same name. */
function dataColumns(engines: Options['engines']): Column<RunSummary>[] {
  return [
    { key: 'engine', header: 'Engine', width: '11%', value: run => engineLabel(run, engines), render: run => engineLabel(run, engines) || '—' },
    { key: 'version', header: 'Engine version', width: '11%', value: run => engineVersionLabel(run.engine_version), render: run => <span className="flex flex-col" title={run.engine_git_sha}>
      <span>{engineVersionLabel(run.engine_version)}</span><span className={NOTE}>{run.engine_git_sha.slice(0, 7)}</span>
    </span> },
    { key: 'dataset', header: 'Dataset', width: '14%', value: inputName },
    { key: 'eval', header: 'Eval type', width: '12%', value: run => run.engine },
    { key: 'model', header: 'Model', width: '14%', value: run => run.combo.model },
    { key: 'tier', header: 'Tier', width: '9%', value: run => run.combo.tier },
    { key: 'effort', header: 'Effort', width: '8%', value: run => run.combo.effort },
    { key: 'status', header: 'Status', width: '17%', value: run => statusLabel(run, Boolean(run.cancel_requested)), render: run => <HistoryStatus run={run} /> },
  ];
}

type RunsPage = Awaited<ReturnType<EvalApi['runs']>>;
/** Page through runs, refresh active rows and let users select runs to compare or delete. */
export function History({ api, onOpen }: { api: EvalApi; onOpen?: (id: string) => void }) {
  const evalNavigate = useEvalNavigate();
  const open = onOpen ?? (id => evalNavigate({ view: 'run', run: id }));
  const queryClient = useQueryClient();
  const [sorting, setSorting] = useState(false);
  const [selected, setSelected] = useState<string[]>([]);
  const [toDelete, setToDelete] = useState<RunSummary[] | null>(null);
  const deleteTrigger = useRef<HTMLElement | null>(null);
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
  const catalog = useQuery({ ...evalOptionsQuery(api, 'dataset'), enabled: Boolean(runs?.length), staleTime: Infinity });
  const historyColumns = dataColumns(catalog.data?.engines ?? []);
  const loading = list.isFetching || catalog.isFetching;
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
  const failure = list.error ?? catalog.error ?? poll.error;
  const error = failure ? errorMessage(failure) : '';
  const fetchNext = list.fetchNextPage;
  const loaded = catalog.data ? runs ?? [] : [];
  // The Status filter offers the base run status (done, partial, …), not each run's long display label.
  const filterColumns: FilterColumn<RunSummary>[] = historyColumns.map(column => ({ key: column.key, label: column.key === 'eval' ? 'Eval' : column.header, value: column.key === 'status' ? run => run.status : column.value }));
  const { query, setQuery, filterSpecs, visible, active } = useSearchFilter(loaded, historyColumns, filterColumns, run => JSON.stringify(savedConfiguration(run)));
  const exhaustive = active || sorting;
  // Search, filters and sorting must include the entire history, using summaries only.
  useEffect(() => {
    if (exhaustive && list.hasNextPage && !list.isFetching && !list.error) void fetchNext();
  }, [exhaustive, list.hasNextPage, list.isFetching, list.error, fetchNext]);
  // A run can be ticked when it can be compared or deleted. Compare and Delete then check the whole selection.
  const selectDisabled = (run: RunSummary) => canCompareRun(run) || canDeleteRun(run) ? undefined : 'No finished results';
  const selectedRuns = (runs ?? []).filter(run => selected.includes(run.run_id));
  const compareReason = !selectedRuns.length ? 'Select runs to compare'
    : !selectedRuns.every(canCompareRun) ? 'Some selected runs have no finished results'
    : selectedRuns.length > MAX_COMPARE_COMBOS ? `Compare up to ${MAX_COMPARE_COMBOS} runs` : undefined;
  const deleteReason = !selectedRuns.length ? 'Select runs to delete' : !selectedRuns.every(canDeleteRun) ? 'Only your finished runs can be deleted' : undefined;
  // The table owns sorting. Load the full history when a header changes the sort.
  const openRun = (run: RunSummary) => canCompareRun(run) ? evalNavigate({ view: 'compare', runs: [run.run_id] }) : open(run.run_id);
  const columns: Column<RunSummary>[] = [
    { key: 'select', header: '', srHeader: 'Select', width: '4%', value: () => null, sortable: false, render: run => {
      const reason = selectDisabled(run);
      return <Checkbox aria-label={`Select ${runName(run)}`} checked={selected.includes(run.run_id)}
        className="history-select size-5 min-h-5 min-w-5" aria-disabled={Boolean(reason)} title={reason} onCheckedChange={checked => {
          if (reason) return;
          setSelected(previous => checked ? [...previous, run.run_id] : previous.filter(id => id !== run.run_id));
        }} />;
    } },
    ...historyColumns,
  ];
  return <section className="history"><h1>History</h1>
    <SearchFilterBar label="Search history" placeholder="Search saved settings, names, descriptions…" query={query} onSearch={setQuery} filters={filterSpecs} />
    {error && <div role="alert">{error}{exhaustive && ' Results are incomplete until history finishes loading.'}<Button disabled={loading} onClick={() => { if (list.error) void (list.isFetchNextPageError ? list.fetchNextPage() : list.refetch()); if (catalog.error) void catalog.refetch(); if (poll.error) void poll.refetch(); }}>Retry history</Button></div>}
    {runs && runs.length === 0 ? <p>No saved runs yet.</p> : runs && catalog.data && <>
      <div className="history-compare">
        <Button type="button" disabled={Boolean(compareReason)} title={compareReason} aria-describedby={compareReason ? 'history-compare-reason' : undefined} onClick={() => evalNavigate({ view: 'compare', runs: selected })}>Compare</Button>
        {compareReason && <span id="history-compare-reason" className="text-xs text-muted-foreground">{compareReason}</span>}
        <Button type="button" variant="outline" disabled={Boolean(deleteReason)} title={deleteReason} aria-describedby={deleteReason ? 'history-delete-reason' : undefined} onClick={event => { deleteTrigger.current = event.currentTarget; setToDelete(selectedRuns); }}>Delete</Button>
        {deleteReason && <span id="history-delete-reason" className="text-xs text-muted-foreground">{deleteReason}</span>}
        <span className={NOTE} aria-live="polite">{selected.length} selected</span>
      </div>
      <DataTable resizable searchThreshold={Infinity} rows={visible} columns={columns} rowKey={run => run.run_id} ariaLabel="Run history" onRowClick={openRun}
        onSort={() => setSorting(true)} empty="No runs match these filters." footer={<span>{visible.length} {visible.length === 1 ? 'run' : 'runs'}</span>} />
    </>}
    {loading && <p role="status">{exhaustive ? 'Loading full history for search, filters and sorting…' : 'Loading history…'}</p>}<SlowStartNotice pending={loading && !error && !catalog.data} />
    {list.hasNextPage && !error && <Button disabled={loading} onClick={() => void list.fetchNextPage()}>Load more</Button>}
    <DeleteRunsDialog api={api} runs={toDelete} returnFocus={deleteTrigger} onClose={() => setToDelete(null)} onDeleted={() => setSelected([])} />
  </section>;
}
