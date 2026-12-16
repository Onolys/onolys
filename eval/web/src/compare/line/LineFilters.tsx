import { ALL_SESSIONS, type CompareUrlState } from '../compareUrl';
import { sessionLabel, type SessionLabels } from '../sessionLabel';
import { Button, Checkbox, Select, StatusChip } from '@ds';
import type { LineMatch, ReportCode } from '../compareApi';

/** Line view filters, reason visibility, and the differing-lines count. */
export function LineFilters({ state, sessionId, sessions, labels, codes, differing, laneLabel, reasons, sessionOnly, change }: {
 state: CompareUrlState; sessionId: string; labels: SessionLabels; sessions: LineMatch[]; codes: ReportCode[];
 differing: number; sessionOnly?: boolean; laneLabel: (key:string)=>string; reasons?: { shown: boolean; setShown: (shown: boolean) => void };
 change: (next: Partial<CompareUrlState>) => void;
}) {
 const pair = state.rowLane && state.columnLane;
 return <div className="line-filters">
   <label>Session<Select value={state.session ?? sessionId} onChange={event => change({ session: event.target.value })}><option value={ALL_SESSIONS}>All sessions</option>{sessions.map(item => <option key={item.session_id} value={item.session_id}>{sessionLabel(labels, item.session_id)} · {item.matched_lines === null ? 'unavailable' : `${item.matched_lines} matched lines`}</option>)}</Select></label>
   {!sessionOnly && <>
    <label>{pair ? `Rows (${laneLabel(state.rowLane!)})` : 'Human code'}<Select value={state.code ?? ''} onChange={event => change({ code: event.target.value || undefined })}><option value="">All codes</option>{codes.map(code => <option key={code.id} value={code.id}>{code.id.toUpperCase()} · {code.label}</option>)}</Select></label>
    <label>{pair ? `Columns (${laneLabel(state.columnLane!)})` : 'Prediction code'}<Select value={state.metric ?? ''} onChange={event => change({ metric: event.target.value || undefined })}><option value="">All predictions</option>{codes.map(code => <option key={code.id} value={code.id}>{code.id.toUpperCase()} · {code.label}</option>)}</Select></label>
    {!pair && <label><Checkbox checked={state.only === 'disagree'} onCheckedChange={checked => change({ only: checked === true ? 'disagree' : undefined })} />Only disagreements</label>}
    {reasons && <label><Checkbox role="switch" checked={reasons.shown} onCheckedChange={checked => reasons.setShown(checked === true)} />Show reasons</label>}
    {state.combo && <span className="line-combo-filter">Combo {laneLabel(state.combo)}<Button type="button" variant="ghost" size="icon-sm" aria-label="Clear combo filter" onClick={() => change({ combo: undefined })}>×</Button></span>}
    {pair && <Button type="button" variant="outline" size="sm" onClick={() => change({ rowLane: undefined, columnLane: undefined, code: undefined, metric: undefined })}>Clear confusion filter</Button>}
    {!pair && <span className="line-differing"><StatusChip tone={differing > 0 ? 'flagged' : 'muted'}>{differing} differing {differing === 1 ? 'line' : 'lines'}</StatusChip></span>}
   </>}
  </div>;
}
