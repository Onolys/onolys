import { HUMAN } from '../../constants';
import { ALL_SESSIONS, type CompareUrlState } from '../compareUrl';
import { sessionLabel, type SessionLabels } from '../sessionLabel';
import { Checkbox, Select, StatusChip } from '@ds';
import type { LineMatch, ReportCode } from '../compareApi';

/** Line view filters, reason visibility, and the differing-lines count. */
export function LineFilters({ state, sessionId, sessions, labels, codes, differing, runs, reasons, sessionOnly, change }: {
 state: CompareUrlState; sessionId: string; labels: SessionLabels; sessions: LineMatch[]; codes: ReportCode[];
 differing: number; sessionOnly?: boolean; runs: { key: string; label: string }[]; reasons?: { shown: boolean; setShown: (shown: boolean) => void };
 change: (next: Partial<CompareUrlState>) => void;
}) {
 /** Set or clear one lane's code, keeping the other lanes' filters. */
 const setCode = (lane: string, code: string) => {
  const next = { ...state.codes };
  if (code) next[lane] = code;
  else delete next[lane];
  change({ codes: Object.keys(next).length ? next : undefined });
 };
 const laneCode = (lane: string, label: string) => <label key={lane}>{label}<Select value={state.codes?.[lane] ?? ''} onChange={event => setCode(lane, event.target.value)}><option value="">All codes</option>{codes.map(code => <option key={code.id} value={code.id}>{code.id.toUpperCase()} · {code.label}</option>)}</Select></label>;
 return <div className="line-filters">
   <label>Session<Select value={state.session ?? sessionId} onChange={event => change({ session: event.target.value })}><option value={ALL_SESSIONS}>All sessions</option>{sessions.map(item => <option key={item.session_id} value={item.session_id}>{sessionLabel(labels, item.session_id)} · {item.matched_lines === null ? 'unavailable' : `${item.matched_lines} matched lines`}</option>)}</Select></label>
   {!sessionOnly && <>
    {laneCode(HUMAN, 'Human code')}
    {runs.map(run => laneCode(run.key, `${run.label} code`))}
    <label><Checkbox checked={state.only === 'disagree'} onCheckedChange={checked => change({ only: checked === true ? 'disagree' : undefined })} />Only disagreements</label>
    {reasons && <label><Checkbox role="switch" checked={reasons.shown} onCheckedChange={checked => reasons.setShown(checked === true)} />Show reasons</label>}
    <span className="line-differing"><StatusChip tone={differing > 0 ? 'flagged' : 'muted'}>{differing} differing {differing === 1 ? 'line' : 'lines'}</StatusChip></span>
   </>}
  </div>;
}
