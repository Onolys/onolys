import { useEffect, useState } from 'react';
import type { RunSummary } from '../api';
import { isActiveStatus } from '../constants';
import { StatTile } from '../ui/StatTile';
import './run.css';
import { NOTE, Disclosure, formatDate, formatElapsed } from '@ds';

export const /** Show approximate dollars to four decimal places or a dash if no price is available. */ formatEstimatedCost = (cost: number | null) => cost == null ? '—' : `~$${cost.toFixed(4)}`;
const /** Use US grouping separators for large token counts. */ number = (n: number) => n.toLocaleString('en-US');

/** Input/output tokens, est. cost (unpriced detail in a popover) and started/elapsed, plus the muted STT caveat. */
export function UsageTiles({ run, now: fixedNow }: { run: RunSummary; now?: number }) {
  const active = isActiveStatus(run.status);
  const [clock, setClock] = useState(() => Date.now());
  useEffect(() => {
    if (!active || fixedNow !== undefined) return;
    const timer = setInterval(() => setClock(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [active, fixedNow]);
  const now = fixedNow ?? clock;
  const start = Date.parse(run.created_at);
  const end = run.cancelled_at ? Date.parse(run.cancelled_at) : active ? now : NaN;
  const elapsed = Number.isNaN(start) || Number.isNaN(end) ? null : formatElapsed(end - start, 'units');
  const unpriced = run.unpriced_units;
  return <div className="run-usage">
    <div className="run-tiles">
      <StatTile label="Input tokens" value={number(run.usage.input_tokens)} />
      <StatTile label="Output tokens" value={number(run.usage.output_tokens)} />
      <StatTile label="Est. cost" value={formatEstimatedCost(run.cost_usd_est)}
        sub={unpriced > 0 ? <Disclosure label={`${unpriced} unpriced`}>{`${unpriced} ${unpriced === 1 ? 'unit has' : 'units have'} no price data, so the estimate is incomplete.`}</Disclosure> : undefined} />
      <StatTile label="Started" value={formatDate(run.created_at, { time: true })} sub={elapsed ? `Elapsed ${elapsed}` : undefined} />
    </div>
    <p className={`${NOTE} mt-2`}>Cost is an estimate. Speech-to-text is not included.</p>
  </div>;
}
