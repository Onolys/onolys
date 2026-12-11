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

/** Error popup for a failed unit (catalog meaning, copyable ids, per-unit Logs link). The parent opens it, for example when the unit's table row is clicked. */
export function UnitErrorDialog({ unit, open, onOpenChange, returnFocus }: { unit: RunUnit; open: boolean; onOpenChange: (open: boolean) => void; returnFocus: RefObject<HTMLElement | null> }) {
  const info = describeError(unit.error_code);
  const code = info.code || ClientErrorCode.UNKNOWN;
  const logs = unitLogsUrl(unit.unit_id);
  return <AppDialog open={open} onOpenChange={onOpenChange} title={`Unit ${unit.unit_id} failed`} returnFocus={returnFocus}>
    <div className="run-error-body">
      <div className="run-chips">
        <StatusChip tone="failed" className="font-mono">{code}</StatusChip>
        {unit.stage ? <StatusChip tone="neutral">{unit.stage}</StatusChip> : null}
      </div>
      <div><h3 className="run-error-title">{info.title}</h3><p>{info.explanation}</p></div>
      <CopyField label="Unit id" value={unit.unit_id} />
      <CopyField label="Session id" value={unit.session_id} />
      <CopyField label="Error code" value={code} />
      {logs
        ? <a className="run-logs" href={logs} target="_blank" rel="noopener noreferrer"><SquareArrowOutUpRight aria-hidden="true" />Logs</a>
        : <span className="run-logs is-disabled" aria-disabled="true" title="No logs yet: this unit has no worker run id"><SquareArrowOutUpRight aria-hidden="true" /><span>Logs</span></span>}
    </div>
  </AppDialog>;
}
