import { useEffect, useRef, useState, type RefObject } from 'react';
import { ClientErrorCode } from '../../../../onolys/web/src/api/errorCodes';
import { DataTable, NOTE, SearchFilterBar, Spinner, StatusChip, useSearchFilter, type ChipTone, type Column } from '@ds';
import type { EvalApi, RunDetail, RunUnit } from '../api';
import { JsonDialog } from '../JsonViewer';
import { CopyField } from '../ui/CopyField';
import { errorMessage } from '../ui/errorMessage';
import { UnitOutputSummary, unitOutputEntries } from './UnitOutputSummary';
import { UnitDetailsDialog } from './UnitDetailsDialog';
import './run.css';

/** Filters offered for the unit columns, in display order. */
const FILTER_ORDER = ['status', 'engine', 'model', 'tier', 'effort', 'session'];
const STATUS_TONE: Record<string, ChipTone> = { done: 'done', failed: 'failed', running: 'progress', queued: 'neutral', cancelled: 'muted' };

/** Keep a planned unit’s row and details stable when its worker ID becomes available. */
function unitKey(unit: RunUnit): string {
  return JSON.stringify([unit.session_id, unit.combo_key, unit.repeat]);
}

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

/** Show progress and link each unit row to its details, error or output. */
export function UnitTable({ api, runId, run }: { api: EvalApi; runId: string; run: RunDetail }) {
  const [active, setActive] = useState<{ id: string; open: boolean; output: boolean } | null>(null);
  const trigger = useRef<HTMLElement | null>(null);
  const attempt = (unit: RunUnit) => `${unit.repeat + 1} / ${run.repeats}`;
  const result = (unit: RunUnit) => unit.status === 'failed' ? unit.error_code ?? ClientErrorCode.UNKNOWN : unit.status === 'done' ? 'Output' : null;
  const columns: Column<RunUnit>[] = [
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
  const filterColumns = FILTER_ORDER.map(key => columns.find(column => column.key === key)!).map(({ key, header, value }) => ({ key, label: header, value }));
  const { query, setQuery, filterSpecs, visible } = useSearchFilter(run.units, columns, filterColumns);
  const open = (unit: RunUnit) => { trigger.current = document.activeElement instanceof HTMLElement ? document.activeElement : null; setActive({ id: unitKey(unit), open: true, output: unit.status === 'done' }); };
  const selected = run.units.find(unit => unitKey(unit) === active?.id);
  const onOpenChange = (next: boolean) => setActive(previous => previous && { ...previous, open: next });
  return <section className="run-units" aria-label="Unit progress">
    <h2 className="run-units-heading">Unit progress</h2>
    <p className="run-units-explainer">Each unit is one attempt for a session.</p>
    <SearchFilterBar label="Search units" placeholder="Search sessions, engines, models, status, error codes…" query={query} onSearch={setQuery} filters={filterSpecs} />
    <DataTable resizable searchThreshold={Infinity} rows={visible} columns={columns} rowKey={unitKey} ariaLabel="Unit progress" empty="No units match."
      rowTone={u => u.status === 'failed' ? 'danger' : undefined} onRowClick={open} />
    <p className={`${NOTE} mt-2`}>Click a column header to sort; click a row to open its details.</p>
    {active && selected && (active.output
      ? <UnitOutputDialog key={active.id} api={api} runId={runId} unit={selected} open={active.open} onOpenChange={onOpenChange} returnFocus={trigger} />
      : <UnitDetailsDialog key={active.id} unit={selected} attempt={attempt(selected)} open={active.open} onOpenChange={onOpenChange} returnFocus={trigger} />)}
  </section>;
}
