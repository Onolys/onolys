import { useEffect, useRef, useState, type RefObject } from 'react';
import { ClientErrorCode } from '../../../../onolys/web/src/api/errorCodes';
import { NOTE, Spinner, StatusChip, type ChipTone } from '@ds';
import type { EvalApi, RunDetail, RunUnit } from '../api';
import { JsonDialog } from '../JsonViewer';
import { CopyField } from '../ui/CopyField';
import { errorMessage } from '../ui/errorMessage';
import { UnitOutputSummary, unitOutputEntries } from './UnitOutputSummary';
import { ResizableTable, type ResizableColumn } from '../ui/ResizableTable';
import { SearchFilterBar, type FilterSpec } from '../ui/SearchFilterBar';
import { UnitErrorDialog } from './UnitErrorDialog';
import './run.css';

/** Filters offered for the unit columns, in display order. */
const FILTER_ORDER = ['status', 'engine', 'model', 'tier', 'effort', 'session'];
const STATUS_TONE: Record<string, ChipTone> = { done: 'done', failed: 'failed', running: 'progress', queued: 'neutral', cancelled: 'muted' };

/** Saved output of one unit in a popup, fetched on demand when the unit row omits it. Stays mounted after closing so focus can return to the row. */
function UnitOutputDialog({ api, runId, unit, open, onOpenChange, returnFocus }: { api: EvalApi; runId: string; unit: RunUnit; open: boolean; onOpenChange: (open: boolean) => void; returnFocus: RefObject<HTMLElement | null> }) {
  const [output, setOutput] = useState<unknown>(unit.output);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (output !== undefined) return;
    const controller = new AbortController();
    api.output(runId, unit.unit_id, controller.signal).then(value => { if (!controller.signal.aborted) setOutput(value); }).catch(e => { if (!controller.signal.aborted) setError(errorMessage(e)); });
    return () => controller.abort();
  }, [api, runId, unit.unit_id, output, attempt]);
  const entries = unitOutputEntries(output);
  return <JsonDialog open={open} onOpenChange={onOpenChange} title="Unit output" returnFocus={returnFocus} extra={<CopyField label="Unit id" value={unit.unit_id} />}
    summary={entries.codes.length + entries.globals.length > 0 ? <UnitOutputSummary {...entries} /> : undefined}
    value={output} loading={!error && output === undefined} error={error || undefined}
    onRetry={() => { setError(''); setAttempt(n => n + 1); }} />;
}

type Filters = Record<string, string[]>;

/** Unit progress: searchable, filterable, sortable fixed-layout table with resizable columns. Clicking a failed unit's row opens its error details; clicking a done unit's row opens its output. */
export function UnitTable({ api, runId, run }: { api: EvalApi; runId: string; run: RunDetail }) {
  const [query, setQuery] = useState('');
  const [filters, setFilters] = useState<Filters>({});
  const [active, setActive] = useState<{ id: string; open: boolean } | null>(null);
  const trigger = useRef<HTMLElement | null>(null);
  const attempt = (unit: RunUnit) => `${unit.repeat + 1} / ${run.repeats}`;
  const result = (unit: RunUnit) => unit.status === 'failed' ? unit.error_code ?? ClientErrorCode.UNKNOWN : unit.status === 'done' ? 'Output' : null;
  const columns: ResizableColumn<RunUnit>[] = [
    { key: 'session', width: '14%', header: 'Session', value: u => u.session_id },
    { key: 'engine', width: '9%', header: 'Engine', value: u => u.engine },
    { key: 'model', width: '14%', header: 'Model', value: u => u.combo.model },
    { key: 'tier', width: '7%', header: 'Tier', priority: 'low', value: u => u.combo.tier },
    { key: 'effort', width: '9%', header: 'Effort', priority: 'low', value: u => u.combo.effort },
    { key: 'attempt', width: '10%', header: 'Attempt', value: attempt },
    { key: 'status', width: '13%', header: 'Status', value: u => u.status, render: u => <StatusChip tone={STATUS_TONE[u.status] ?? 'neutral'}>{u.status === 'running' && <Spinner />}{u.status}</StatusChip> },
    { key: 'stage', width: '8%', header: 'Stage', priority: 'low', value: u => u.stage || null, render: u => u.stage || '—' },
    { key: 'result', width: '16%', header: 'Result', value: result, render: u => u.status === 'failed' ? <StatusChip tone="failed" className="font-mono">{result(u)}</StatusChip>
      : u.status === 'done' ? <span className="text-muted-foreground">Output</span> : '—' },
  ];
  const filterColumns = [...columns.filter(column => ['status', 'engine', 'model', 'tier', 'effort', 'session'].includes(column.key))]
    .sort((x, y) => FILTER_ORDER.indexOf(x.key) - FILTER_ORDER.indexOf(y.key));
  const filterSpecs: FilterSpec[] = filterColumns.map(column => ({
    key: column.key, label: column.header,
    options: [...new Set(run.units.map(unit => String(column.value(unit) ?? '')).filter(Boolean))].sort((x, y) => x.localeCompare(y, undefined, { numeric: true })),
    selected: filters[column.key] ?? [], onChange: values => setFilters(previous => ({ ...previous, [column.key]: values })),
  }));
  const needle = query.trim().toLocaleLowerCase();
  const visible = run.units.filter(unit => {
    if (filterColumns.some(column => filters[column.key]?.length && !filters[column.key].includes(String(column.value(unit) ?? '')))) return false;
    return !needle || columns.some(column => String(column.value(unit) ?? '').toLocaleLowerCase().includes(needle));
  });
  const open = (unit: RunUnit) => { trigger.current = document.activeElement instanceof HTMLElement ? document.activeElement : null; setActive({ id: unit.unit_id, open: true }); };
  const selected = run.units.find(unit => unit.unit_id === active?.id);
  const onOpenChange = (next: boolean) => setActive(previous => previous && { ...previous, open: next });
  return <section className="run-units" aria-label="Unit progress">
    <h2 className="run-units-heading">Unit progress</h2>
    <p className="run-units-explainer">Each unit is one attempt for a session.</p>
    <SearchFilterBar label="Search units" placeholder="Search sessions, engines, models, status, error codes…" query={query} onSearch={setQuery} filters={filterSpecs} />
    <ResizableTable rows={visible} columns={columns} rowKey={u => u.unit_id} ariaLabel="Unit progress" empty="No units match."
      rowTone={u => u.status === 'failed' ? 'danger' : undefined} rowClickable={u => u.status === 'failed' || u.status === 'done'} onRowClick={open} />
    <p className={`${NOTE} mt-2`}>Click a column header to sort; click a row to open its output or error details.</p>
    {selected?.status === 'failed' && <UnitErrorDialog key={selected.unit_id} unit={selected} open={active!.open} onOpenChange={onOpenChange} returnFocus={trigger} />}
    {selected?.status === 'done' && <UnitOutputDialog key={selected.unit_id} api={api} runId={runId} unit={selected} open={active!.open} onOpenChange={onOpenChange} returnFocus={trigger} />}
  </section>;
}
