import { useEffect, useState } from 'react';
import { ClientErrorCode } from '../../../../onolys/web/src/api/errorCodes';
import { Button, NOTE, Select, Spinner, StatusChip, type ChipTone, DataTable, type Column } from '@ds';
import type { EvalApi, RunDetail, RunUnit } from '../api';
import { JsonDialog } from '../JsonViewer';
import { CopyField } from '../ui/CopyField';
import { errorMessage } from '../ui/errorMessage';
import { UnitOutputSummary, unitOutputEntries } from './UnitOutputSummary';
import { UnitErrorBadge } from './UnitErrorDialog';
import './run.css';

const STATUS_TONE: Record<string, ChipTone> = { done: 'done', failed: 'failed', running: 'progress', queued: 'neutral', cancelled: 'muted' };

/** Open saved output in a dialog and fetch it on demand if the unit row omits it. */
function UnitOutput({ api, runId, unit }: { api: EvalApi; runId: string; unit: RunUnit }) {
  const [open, setOpen] = useState(false);
  const [output, setOutput] = useState<unknown>(unit.output);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!open || output !== undefined) return;
    const controller = new AbortController();
    api.output(runId, unit.unit_id, controller.signal).then(value => { if (!controller.signal.aborted) setOutput(value); }).catch(e => { if (!controller.signal.aborted) setError(errorMessage(e)); });
    return () => controller.abort();
  }, [api, runId, unit.unit_id, open, output, attempt]);
  return <>
    <Button type="button" variant="outline" size="sm" className="run-compact" onClick={() => setOpen(true)}>View JSON</Button>
    <JsonDialog open={open} onOpenChange={setOpen} title="Unit output" extra={<CopyField label="Unit id" value={unit.unit_id} />}
      summary={(() => { const entries = unitOutputEntries(output); return entries.codes.length + entries.globals.length > 0 ? <UnitOutputSummary {...entries} /> : undefined; })()}
      value={output} loading={open && !error && output === undefined} error={error || undefined}
      onRetry={() => { setError(''); setAttempt(n => n + 1); }} />
  </>;
}

type Filters = { status: string; engine: string; model: string };
/** Populate status, engine and model choices from actual rows and require a match on every selected field. */
function UnitFilters({ units, modelOf, setFilter }: { units: readonly RunUnit[]; modelOf: (unit: RunUnit) => string; setFilter: (fn: ((unit: RunUnit) => boolean) | null) => void }) {
  const [values, setValues] = useState<Filters>({ status: '', engine: '', model: '' });
  const options = (get: (unit: RunUnit) => string) => [...new Set(units.map(get).filter(Boolean))].sort();
  const change = (key: keyof Filters) => (value: string) => {
    const next = { ...values, [key]: value }; setValues(next);
    setFilter(next.status || next.engine || next.model ? unit => (!next.status || unit.status === next.status) && (!next.engine || unit.engine === next.engine) && (!next.model || modelOf(unit) === next.model) : null);
  };
  const select = (key: keyof Filters, label: string, all: string, items: string[]) =>
    <Select className="run-filter" aria-label={label} value={values[key]} onChange={e => change(key)(e.target.value)}>
      <option value="">{all}</option>{items.map(item => <option key={item} value={item}>{item}</option>)}
    </Select>;
  return <>
    {select('status', 'Filter by status', 'All statuses', options(unit => unit.status))}
    {select('engine', 'Filter by engine', 'All engines', options(unit => unit.engine))}
    {select('model', 'Filter by model', 'All models', options(modelOf))}
  </>;
}

/** Unit progress: searchable, filterable, sortable fixed-layout table. Failed units show an error badge; done units open their output in a popup. */
export function UnitTable({ api, runId, run }: { api: EvalApi; runId: string; run: RunDetail }) {
  const modelOf = (unit: RunUnit) => unit.combo.model;
  const attempt = (unit: RunUnit) => `${unit.repeat + 1} / ${run.repeats}`;
  const result = (unit: RunUnit) => unit.status === 'failed' ? unit.error_code ?? ClientErrorCode.UNKNOWN : unit.status === 'done' ? 'Output' : null;
  const columns: Column<RunUnit>[] = [
    { key: 'session', width: '14%', header: 'Session', value: u => u.session_id },
    { key: 'engine', width: '9%', header: 'Engine', value: u => u.engine },
    { key: 'model', width: '14%', header: 'Model', value: modelOf },
    { key: 'tier', width: '7%', header: 'Tier', priority: 'low', value: u => u.combo.tier },
    { key: 'effort', width: '9%', header: 'Effort', priority: 'low', value: u => u.combo.effort },
    { key: 'attempt', width: '10%', header: 'Attempt', value: attempt },
    { key: 'status', width: '13%', header: 'Status', value: u => u.status, render: u => <StatusChip tone={STATUS_TONE[u.status] ?? 'neutral'}>{u.status === 'running' && <Spinner />}{u.status}</StatusChip> },
    { key: 'stage', width: '8%', header: 'Stage', priority: 'low', value: u => u.stage || null, render: u => u.stage || '—' },
    { key: 'result', width: '16%', header: 'Result', value: result, render: u => u.status === 'failed' ? <UnitErrorBadge unit={u} />
      : u.status === 'done' ? <UnitOutput api={api} runId={runId} unit={u} /> : '—' },
  ];
  return <section className="run-units" aria-label="Unit progress">
    <h2 className="run-units-heading">Unit progress</h2>
    <p className="run-units-explainer">Each unit is one attempt for a session.</p>
    <DataTable rows={run.units} columns={columns} rowKey={u => u.unit_id} searchLabel="Search units" empty="No units match."
      rowTone={u => u.status === 'failed' ? 'danger' : undefined}
      filters={({ setFilter }) => <UnitFilters units={run.units} modelOf={modelOf} setFilter={setFilter} />} />
    <p className={`${NOTE} mt-2`}>Click a column header to sort; click an error code for details.</p>
  </section>;
}
