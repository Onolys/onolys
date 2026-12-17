import type { ReactNode } from 'react';
import { NOTE, Select, DataTable, type Column, Disclosure } from '@ds';
import { GLOBAL_RATING_IDS } from '../constants';
import type { CompareGlobals, GlobalRepeat, GlobalSession, GlobalTip } from './compareApi';
import type { CompareTabProps } from './compareTypes';
import { ALL_SESSIONS } from './compareUrl';
import { comboLetterOf, itemLabel } from './report/helpers';
import { sessionLabel, type SessionLabels } from './sessionLabel';

type GlobalKey = (typeof GLOBAL_RATING_IDS)[number];
type GlobalRow = { session: GlobalSession; global: GlobalKey };
type ScoreRun = { key: string; label: string };
type ScoreTableProps = { sessions: GlobalSession[]; runs: ScoreRun[] };

/** Sort saved attempts by repeat number without mutating the session data. */
function orderedRepeats(session: GlobalSession, run: string) {
 return [...(session.runs[run] ?? [])].sort((a, b) => a.repeat - b.repeat);
}

/** Join a run's ratings in repeat order, optionally adding the reason beside each missing score. */
function scoreText({ session, global }: GlobalRow, run: string, withReason = false) {
 const repeats = orderedRepeats(session, run);
 if (!repeats.length) return withReason ? 'n/a · No saved output' : 'n/a';
 return repeats.map(repeat => {
  const value = repeat.globals[global];
  if (value !== undefined) return String(value);
  return withReason ? `n/a · ${repeat.na?.reason ?? 'No saved score for this global'}` : 'n/a';
 }).join(' / ');
}

/** Compare one session's human ratings with each run, placing each global on its own row. */
function SessionScoreTable({ sessions, runs }: ScoreTableProps) {
 const rows = sessions.flatMap(session => GLOBAL_RATING_IDS.map(global => ({ session, global })));
 const columns: Column<GlobalRow>[] = [
  { key: 'global', header: 'Global', value: row => itemLabel(row.global), sortable: false },
  { key: 'human', header: 'Human', value: row => row.session.human[row.global] ?? 'n/a',
   render: row => row.session.human[row.global] ?? <span title="No human rating">n/a</span>, sortable: false },
  ...runs.map(({ key, label }, index): Column<GlobalRow> => ({
   key: `run:${key}`, header: label, priority: index === 0 ? undefined : 'low',
   value: row => scoreText(row, key, true), render: row => scoreText(row, key), sortable: false,
  })),
 ];

 return <DataTable rows={rows} columns={columns} rowKey={row => `${row.session.session_id}:${row.global}`}
  ariaLabel="Global scores" searchLabel="Search sessions" />;
}

/** Place one session per row and stack the human and run ratings under each global. */
function GlobalScoreMatrix({ sessions, runs, labels }: ScoreTableProps & { labels: SessionLabels }) {
 const columns: Column<GlobalSession>[] = [
  { key: 'session', header: 'Session', value: session => sessionLabel(labels, session.session_id) },
  ...GLOBAL_RATING_IDS.map((global): Column<GlobalSession> => ({
   key: global, header: itemLabel(global), sortable: false,
   value: session => [
    `Human: ${session.human[global] ?? 'n/a · No human rating'}`,
    ...runs.map(({ key, label }) => `${label}: ${scoreText({ session, global }, key, true)}`),
   ].join(' · '),
   render: session => {
    const human = session.human[global];
    return <>
     <span className="block" title={human === undefined ? 'No human rating' : undefined}>Human: {human ?? 'n/a'}</span>
     {runs.map(({ key, label }, index) => <span key={key}
      className={index === 0 ? 'block' : 'block global-matrix-score-low'}
      title={scoreText({ session, global }, key, true)}>{label}: {scoreText({ session, global }, key)}</span>)}
    </>;
   },
  })),
 ];
 return <div className="global-score-matrix">
  <DataTable rows={sessions} columns={columns} rowKey={session => session.session_id}
   ariaLabel="Global scores by session" searchLabel="Search sessions" />
 </div>;
}

/** Present a ranked coaching tip with the transcript quote, alternative and rationale. */
function TipDetails({ tip }: { tip: GlobalTip }) {
 return <article className="space-y-2">
  <h5 className="font-semibold">{tip.rank}. {tip.title || 'Tip'}</h5>
  <dl className="grid gap-1">
   <dt className={NOTE}>Item</dt><dd>{tip.item_id}</dd>
   <dt className={NOTE}>Observation</dt><dd>{tip.observation}</dd>
   <dt className={NOTE}>Quote</dt><dd><blockquote title={tip.quote.turn_id}>{tip.quote.text}</blockquote></dd>
   <dt className={NOTE}>Alternative</dt><dd>{tip.alternative}</dd>
   <dt className={NOTE}>Why it matters</dt><dd>{tip.why_it_matters}</dd>
  </dl>
 </article>;
}

/** Keep each run's reasoning collapsed and group its saved entries by session. */
function RunReasons({ run, sessions, labels }: { run: ScoreRun; sessions: GlobalSession[]; labels?: SessionLabels }) {
 const groups = sessions.flatMap(session => {
  const repeats = orderedRepeats(session, run.key);
  const reasons = repeats.flatMap(repeat => GLOBAL_RATING_IDS.flatMap(global => {
   const reason = repeat.reasons[global];
   return reason && (reason.reason || reason.withheld || reason.evidence.length) ? [{ repeat: repeat.repeat, global, reason }] : [];
  }));
  return reasons.length ? [{ session, repeats, reasons }] : [];
 });
 const label = `Reasons for ${run.label}`;
 return <Disclosure label={label}><section aria-label={label} className="space-y-3">
  {groups.length === 0 && <p className={NOTE}>No saved reasons.</p>}
  {groups.map(({ session, repeats, reasons }) => <div key={session.session_id} className="space-y-3">
   {labels && <h4 className="font-medium">{sessionLabel(labels, session.session_id)}</h4>}
   {reasons.map(({ repeat, global, reason }) => <article key={`${repeat}:${global}`}>
    <h5 className="font-medium">{itemLabel(global)}</h5>
    {repeats.length > 1 && <p className={NOTE}>Repeat {repeat + 1}</p>}
    {reason.reason ? <p className="whitespace-pre-wrap">{reason.reason}</p> :
     reason.withheld && <p className={NOTE}>reason withheld</p>}
    {reason.evidence.map(({ turn_id, quote }, index) =>
     <blockquote key={`${turn_id}:${index}`} title={turn_id} className="whitespace-pre-wrap border-s border-border ps-3">{quote}</blockquote>)}
   </article>)}
  </div>)}
 </section></Disclosure>;
}

/** Show a run's output status and saved coaching tips. */
function RunDetails({ repeats, combo, children }: {
 repeats: GlobalRepeat[];
 combo: string;
 children?: ReactNode;
}) {
 const withTips = repeats.filter(repeat => repeat.tips.length);
 return <section className="space-y-4 rounded-lg border border-border p-4">
  <h3 className="font-semibold">{combo}</h3>
  {!repeats.length && <p className={NOTE}>n/a · No saved output</p>}
  {repeats.map(repeat => repeat.na && <p key={repeat.repeat} className={NOTE}>
   {repeats.length > 1 && `Repeat ${repeat.repeat + 1} · `}n/a · {repeat.na.reason}
  </p>)}
  {children}
  {withTips.length > 0 && <section aria-label={`Tips for ${combo}`} className="space-y-3">
   <h4 className="font-medium">Tips</h4>
   {withTips.map(repeat => <div key={repeat.repeat} className="space-y-3 whitespace-pre-wrap">
    {repeats.length > 1 && <p className={NOTE}>Repeat {repeat.repeat + 1}</p>}
    {repeat.tips.map(tip => <TipDetails key={tip.rank} tip={tip} />)}
   </div>)}
  </section>}
 </section>;
}

/** Switch between the session matrix and detailed ratings as the session changes. */
export function GlobalView({ data, meta, state, navigate, legend, fallback }: {
 data?: CompareGlobals;
 fallback?: ReactNode;
} & Pick<CompareTabProps<CompareGlobals>, 'meta' | 'state' | 'navigate' | 'legend'>) {
 const selected = state.session ?? ALL_SESSIONS;
 const all = selected === ALL_SESSIONS;
 const runs = (state.runs ?? []).map(key => ({ key, label: `Combo ${comboLetterOf(legend, key)}` }));
 const labels = meta.session_labels;
 const sessions = data?.sessions ?? [];
 const options = new Set([
  ...(meta.header.line_sessions ?? []).map(session => session.session_id),
  ...sessions.map(session => session.session_id),
 ]);
 if (!all) options.add(selected);

 return <div className="min-w-0 space-y-4 [overflow-wrap:anywhere]">
  <div className="flex flex-wrap items-center gap-4">
   <label className="flex min-w-0 max-w-full flex-wrap items-center gap-2">Session
    <Select className="min-w-0 max-w-full" value={selected}
     onChange={event => navigate({ ...state, session: event.target.value, turn: undefined })}>
     <option value={ALL_SESSIONS}>All sessions</option>
     {[...options].map(id => <option key={id} value={id}>{sessionLabel(labels, id)}</option>)}
    </Select>
   </label>

  </div>
  {!data ? fallback : sessions.length === 0 ? <p>No sessions available</p> : <>
   {all ? <GlobalScoreMatrix sessions={sessions} runs={runs} labels={labels} /> :
    <SessionScoreTable sessions={sessions} runs={runs} />}
   {all && runs.map(run => <RunReasons key={run.key} run={run} sessions={sessions} labels={labels} />)}
   {sessions.map(session => {
    const details = <div className="space-y-3">{runs.map(run => <RunDetails key={run.key}
     combo={run.label} repeats={orderedRepeats(session, run.key)}>
     {!all && <RunReasons run={run} sessions={[session]} />}
    </RunDetails>)}</div>;
    return all ? <Disclosure key={session.session_id}
     label={`Show details for ${sessionLabel(labels, session.session_id)}`}>{details}</Disclosure> :
     <div key={session.session_id}>{details}</div>;
   })}
  </>}
 </div>;
}
