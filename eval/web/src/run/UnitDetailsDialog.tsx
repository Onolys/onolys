import type { RefObject } from 'react';
import { SquareArrowOutUpRight } from 'lucide-react';
import { ClientErrorCode } from '../../../../onolys/web/src/api/errorCodes';
import type { RunUnit } from '../api';
import { AppDialog } from '../ui/AppDialog';
import { CopyField } from '../ui/CopyField';
import { describeError } from './errorCatalog';
import { unitLogsUrl } from './logsUrl';
import './run.css';
import { StatusChip } from '@ds';

/** Show the selected unit’s progress or failure, its copyable IDs and the worker logs when available. */
export function UnitDetailsDialog({ unit, attempt, open, onOpenChange, returnFocus }: { unit: RunUnit; attempt: string; open: boolean; onOpenChange: (open: boolean) => void; returnFocus: RefObject<HTMLElement | null> }) {
  const info = unit.status === 'failed' ? describeError(unit.error_code) : undefined;
  const code = info?.code || ClientErrorCode.UNKNOWN;
  const logs = unitLogsUrl(unit.unit_id);
  return <AppDialog open={open} onOpenChange={onOpenChange} title={info ? `Unit ${unit.unit_id} failed` : 'Unit details'} returnFocus={returnFocus}>
    <div className="run-unit-details">
      <div className="run-chips">
        {info ? <StatusChip tone="failed" className="font-mono">{code}</StatusChip> : <StatusChip tone="neutral">{unit.status}</StatusChip>}
        {unit.stage ? <StatusChip tone="neutral">{unit.stage}</StatusChip> : null}
      </div>
      {info ? <div><h3 className="run-error-title">{info.title}</h3><p>{info.explanation}</p></div> : <dl><dt>Attempt</dt><dd>{attempt}</dd></dl>}
      <CopyField label="Unit id" value={unit.unit_id} />
      <CopyField label="Session id" value={unit.session_id} />
      {info && <CopyField label="Error code" value={code} />}
      {logs
        ? <a className="run-logs" href={logs} target="_blank" rel="noopener noreferrer"><SquareArrowOutUpRight aria-hidden="true" />Logs</a>
        : <span className="run-logs is-disabled" aria-disabled="true" title="No logs yet: this unit has no worker run id"><SquareArrowOutUpRight aria-hidden="true" /><span>Logs</span></span>}
    </div>
  </AppDialog>;
}
