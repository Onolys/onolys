import { HUMAN } from '../constants';

/** Show all sessions in Session view or Global view. */
export const ALL_SESSIONS = 'all';
export interface CompareUrlState {
 run?: string;
 runs?: string[];
 candidates?: string[];
 origin?: 'history' | 'run';
 originRun?: string;
 view: 'run' | 'compare' | 'history' | 'new';
 tab?: string;
 combo?: string;
 rowLane?: string;
 columnLane?: string;
 code?: string;
 metric?: string;
 session?: string;
 turn?: string;
 only?: string;
}

/** Open the overview for the runs explicitly picked by the caller. */
export function compareOverview(runs: string[], origin: 'history' | 'run'): CompareUrlState {
 return { view: 'compare', tab: 'overview', runs, origin, ...(origin === 'run' ? { originRun: runs[0] } : {}) };
}

const drilldown = ['combo', 'rowLane', 'columnLane', 'code', 'metric', 'session', 'turn', 'only'] as const;
const keys = ['run', 'runs', 'view', 'tab', 'candidates', 'origin', 'originRun', 'globals', ...drilldown] as const;
const /** Drop empty and repeated run IDs while retaining the first occurrence of each. */ uniqueRuns = (runs: string[]) => [...new Set(runs.filter(Boolean))];

/** Read the active eval screen and drill-down filters, defaulting a comparison with no runs to the new-run screen. */
export function parseCompareUrl(search: string | URLSearchParams): CompareUrlState {
 const params = new URLSearchParams(search);
 const view = params.get('view');
 if (view === 'compare') {
  const runs = uniqueRuns((params.get('runs') ?? '').split(','));
  if (runs.length === 0) return { view: 'new' };
  const state: CompareUrlState = { view, runs, tab: params.get('tab') || 'overview' };
  const candidates = uniqueRuns((params.get('candidates') ?? '').split(',').concat(runs));
  if (candidates.length > runs.length) state.candidates = candidates;
  const origin = params.get('origin');
  const originRun = params.get('originRun');
  if (origin === 'history' || (origin === 'run' && originRun)) state.origin = origin;
  if (state.origin === 'run' && originRun) state.originRun = originRun;
  for (const key of drilldown) {
   const value = params.get(key);
   if (value) state[key] = value;
  }
  return state;
 }
 const run = params.get('run');
 if (run) return { view: 'run', run };
 return { view: view === 'history' ? 'history' : 'new' };
}

/** Builds a query string, retaining unrelated query parameters and clearing stale navigation. */
export function buildCompareUrl(state: CompareUrlState, base: string | URLSearchParams = ''): string {
 const params = new URLSearchParams(base);
 keys.forEach(key => params.delete(key));
 if (state.view === 'compare' && state.runs?.length) {
  params.set('view', 'compare');
  const runs = uniqueRuns(state.runs);
  params.set('runs', runs.join(','));
  if (state.tab) params.set('tab', state.tab);
  const candidates = uniqueRuns([...(state.candidates ?? []), ...runs]);
  if (candidates.length > runs.length) params.set('candidates', candidates.join(','));
  if (state.origin === 'history' || (state.origin === 'run' && state.originRun)) params.set('origin', state.origin);
  if (state.origin === 'run' && state.originRun) params.set('originRun', state.originRun);
  for (const key of drilldown) if (state[key]) params.set(key, state[key]);
 } else if (state.view === 'run' && state.run) params.set('run', state.run);
 else if (state.view === 'history') params.set('view', 'history');
 return params.size ? `?${params}` : '';
}

/** Model-to-model confusion uses saved model codes independently of the human code universe. */
export function modelPairFilter(state: CompareUrlState) {
 return Boolean(state.rowLane && state.columnLane && state.rowLane !== HUMAN && state.columnLane !== HUMAN);
}
