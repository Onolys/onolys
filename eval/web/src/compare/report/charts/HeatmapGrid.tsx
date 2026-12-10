import { useState } from 'react';
import { ComboTag } from '../../../ui/ComboTag';
import { EvalLink } from '../../CompareLink';
import type { CompareUrlState } from '../../compareUrl';
import { useReportContext } from '../context';
import { ToggleChipGroup } from '../../../ui/ToggleChipGroup';
import { DETECTION_COST_HINT, comboIndex, comboLetterOf, fmtRow, hasBestMark, itemLabel, metricLabel, num, pivotRows, round2, signed, uniq } from '../helpers';
import { registerChart } from '../registry';
import type { ChartProps, ReportRow } from '../types';
import { Button, StatusChip, Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@ds';
import { COUNT_TOLERANCE, GLOBAL_TOLERANCE, LINE_MULTI } from '../../../constants';

interface Options { rows?: 'item' | 'session'; cols?: 'combo'; cell?: 'confusion' }
const GROUPS: { title: string; kinds: string[] }[] = [
  { title: 'Behavior counts', kinds: ['count', 'total'] }, { title: 'Globals', kinds: ['global'] }, { title: 'Ratios', kinds: ['ratio'] },
];
const /** Average nonempty sets of human ratings for the heatmap reference column. */ mean = (values: number[]) => values.reduce((a, b) => a + b, 0) / values.length;
type Human = { values?: { session_id: string; value: number }[] };

/** Show coding errors, detection outcomes or session costs for each combo. */
function Grid({ rows, options, combos }: ChartProps<Options>) {
  const { failed, state, labels, linked } = useReportContext();
  const by = options.rows === 'session' ? 'session' : 'item';
  const sessionMetric = by === 'session' ? rows[0]?.metric : undefined;
  const detectionSession = sessionMetric === 'detection_item' || sessionMetric === 'detection_cost';
  const ids = uniq(rows.map(r => r[by]).filter((v): v is string => Boolean(v)));
  const cols = combos.filter(c => rows.some(r => r.combo === c.combo.combo_key));
  const cell = (id: string, key: string) => rows.find(r => r[by] === id && r.combo === key);
  const kindOf = (id: string) => rows.find(r => r[by] === id)?.extra.kind as string | undefined;
  const humanOf = (id: string) => (rows.find(r => r[by] === id)?.extra.human ?? undefined) as Human | undefined;
  const showHuman = ids.some(id => humanOf(id));
  const drill = (combo: string, item?: string): CompareUrlState => ({ ...state, view: 'compare', tab: 'deep-dive', runs: [combo], combo, metric: item, code: undefined, session: undefined, turn: undefined, only: undefined });
  const open = (combo: string, id: string): CompareUrlState => (by === 'session'
    ? { view: 'compare', runs: state.runs, tab: 'lines', session: id } : drill(combo, id));
  if (!ids.length) return <p className="chart-empty">No results available</p>;
  const groups = ids.some(kindOf) ? GROUPS.map(g => ({ title: g.title, ids: ids.filter(id => g.kinds.includes(kindOf(id) ?? ''))})).filter(g => g.ids.length)
    : [{ title: '', ids }];
  const label = (id: string) => (by === 'session' ? labels[id] : itemLabel(id));
  const tableLabel = by === 'item' ? 'Metric heatmap' : sessionMetric === 'detection_cost' ? 'Cost by session' : detectionSession ? 'Detection by session' : 'Count error by interview';
  return <div className="chart-grid-wrap">
    <Table className="chart-grid" aria-label={tableLabel}>
      <TableHeader><TableRow><TableHead className="chart-row-label" scope="col">{by === 'session' ? 'Session' : 'Metric'}</TableHead>{showHuman && <TableHead scope="col">Human</TableHead>}
        {cols.map(c => { const key = c.combo.combo_key, fail = failed.get(key);
          return <TableHead scope="col" key={key} className={fail ? 'is-failed' : undefined}>{fail || by === 'session' || !linked ? c.letter : <EvalLink state={drill(key)}>{c.letter}</EvalLink>}
            {fail && <small>failed</small>}</TableHead>; })}</TableRow></TableHeader>
      <TableBody>{groups.map(g => [
        g.title ? <TableRow key={`g-${g.title}`} className="chart-group"><TableHead scope="rowgroup" colSpan={cols.length + 1 + (showHuman ? 1 : 0)}>{g.title}</TableHead></TableRow> : null,
        ...g.ids.map(id => {
          const human = humanOf(id);
          return <TableRow key={id} data-item={by === 'item' ? id : undefined}>
            <TableHead className="chart-row-label" scope="row">{label(id)}</TableHead>
            {showHuman && <TableCell className="chart-human">{human?.values?.length ? String(round2(mean(human.values.map(v => v.value)))) : 'n/a'}</TableCell>}
            {cols.map(c => {
              const key = c.combo.combo_key, r = cell(id, key), bad = failed.has(key);
              if (!r) return <TableCell key={key} className="chart-cell">n/a</TableCell>;
              const hideScore = bad && !detectionSession;
              const best = hasBestMark(r) && !bad && !r.na, within = r.extra.within_tolerance === true && kindOf(id) !== 'ratio' && !r.na && !bad;
              const bias = !bad && !r.na && num(r.extra.bias) !== null ? signed(num(r.extra.bias)!) : null;
              const next = open(key, id);
              const shown = hideScore ? <strong title="n/a: all runs failed">—</strong> : r.na || r.value === null ? <><strong>n/a</strong><small>{r.na?.reason}</small></> : <><strong>{fmtRow(r)}</strong>{bias !== null && <span className="chart-bias"> ({bias})</span>}{by === 'session' && !detectionSession && <small>n={r.n} · {r.repeats} repeats</small>}</>;
              const title = r.metric === 'detection_cost' && r.value !== null && !r.na ? DETECTION_COST_HINT
                : best ? 'Best in row' : !detectionSession && r.of ? `paired ${r.n} of ${r.of} · ${r.repeats} repeats` : undefined;
              return <TableCell key={key} title={title} className={`chart-cell${within ? ' within-tolerance' : ''}${best ? ' is-best' : ''}${bad ? ' is-failed' : ''}`}>
                {linked ? <EvalLink state={next} aria-label={`${label(id)}, ${c.letter}: open ${by === 'session' ? 'Line view' : 'Deep dive'}`}>{shown}</EvalLink> : <span>{shown}</span>}{best && <span className="ui-sr">best in row</span>}</TableCell>;
            })}
          </TableRow>;
        })])}</TableBody>
    </Table>
    {by === 'item' && <ul className="chart-legend-list" aria-label="Heatmap legend">
      <li>Number: average miss vs human</li><li>(±n): signed bias (+ over-counts, − under-counts)</li>
      <li><span className="chart-swatch within-tolerance" />within tolerance ({COUNT_TOLERANCE} lines / {GLOBAL_TOLERANCE} points)</li><li><span className="chart-swatch is-best" />green: best in row</li>
    </ul>}
    {!detectionSession && failed.size > 0 && <StatusChip tone="failed">Failed combos are excluded from best</StatusChip>}
  </div>;
}

type Confusion = Record<string, Record<string, number>>;
const /** Read the saved counts by human and predicted code, using an empty matrix when absent. */ confusionOf = (r: ReportRow) => (r.extra.confusion ?? {}) as Confusion;

/** Show a combo's human-versus-predicted counts and link cells to filtered transcript disagreements. */
function ConfusionGrid({ rows, combos }: ChartProps<Options>) {
  const { navigate, state } = useReportContext();
  const usable = rows.filter(r => !r.na && r.extra.confusion);
  const [choice, setChoice] = useState<string>();
  const current = usable.find(r => r.combo === choice) ?? usable[0];
  if (!current) return <p className="chart-empty">No line-level results available</p>;
  const conf = confusionOf(current), multi = num(current.extra.multi) ?? 0;
  const letter = comboLetterOf(combos, current.combo);
  const humans = Object.keys(conf), preds = uniq(Object.values(conf).flatMap(row => Object.keys(row)));
  const go = (code: string, metric: string) => navigate({ ...state, view: 'compare', tab: 'lines', combo: current.combo, code, metric, session: 'all', turn: undefined, only: 'disagree' });
  const shade = (value: number, total: number, agree: boolean) => {
    if (value <= 0) return undefined; const share = total > 0 ? value / total : 0;
    const pct = (agree ? 15 + share * 55 : 10 + share * 50).toFixed(0);
    return { background: `color-mix(in srgb, var(${agree ? '--score-good' : '--score-fair'}) ${pct}%, transparent)`, color: agree && share > 0.45 ? 'var(--score-good-bg)' : undefined };
  };
  return <div className="chart-confusion-wrap">
    <ToggleChipGroup single label="Confusion combo" value={[current.combo]} onValueChange={([combo]) => setChoice(combo)} items={usable.map(r => ({ value: r.combo, children: <ComboTag index={comboIndex(combos, r.combo)} letter={comboLetterOf(combos, r.combo)} /> }))} />
    <p className="chart-caption">Rows are human codes, columns are {letter}&apos;s codes; {num(current.extra.aligned) ?? 0} aligned lines over {current.n} sessions.</p>
    <div className="chart-confusion" role="table" aria-label="Confusion grid" style={{ ['--cols' as string]: preds.length }}>
      <div role="row" className="chart-conf-row"><span role="columnheader" className="chart-conf-head">Human / {letter}</span>{preds.map(c => <span key={c} role="columnheader" className="chart-conf-head">{c}</span>)}</div>
      {humans.map(h => { const total = preds.reduce((s, c) => s + (conf[h][c] ?? 0), 0);
        return <div key={h} role="row" className="chart-conf-row"><span role="rowheader" className="chart-conf-head chart-conf-rowhead">{h}</span>{preds.map(p => { const v = round2(conf[h][p] ?? 0);
          return <span key={p} role="cell" className="chart-conf-cell"><span className="chart-conf-value" style={shade(v, total, h === p)}><strong>{v}</strong><Button type="button" variant="ghost" size="xs" data-confusion-value={v} disabled={v === 0} aria-label={`Human ${h}, ${letter} ${p}: ${v}`} onClick={() => go(h, p)}>Show lines</Button></span></span>; })}</div>; })}
      <div role="row" className="chart-conf-row"><span role="rowheader" className="chart-conf-head chart-conf-rowhead">multi (multiple codes on either side)</span><span role="cell" className="chart-conf-cell"><span className="chart-conf-value"><strong>{round2(multi)}</strong><Button type="button" variant="ghost" size="xs" data-confusion-multi data-confusion-value={round2(multi)} disabled={!multi} aria-label={`Multi-code lines, ${letter}: ${round2(multi)}`} onClick={() => go(LINE_MULTI, LINE_MULTI)}>Show lines</Button></span></span></div>
    </div>
    <StatusChip tone="neutral">Multi-code lines are kept in their own row so totals match.</StatusChip>
  </div>;
}

/** Render the report section as a results grid or a line confusion matrix. */
function HeatmapGrid(props: ChartProps<Options>) {
  return props.options.cell === 'confusion' ? <ConfusionGrid {...props} /> : <Grid {...props} />;
}

registerChart<Options>({
  id: 'heatmap.grid', Component: HeatmapGrid,
  pivot: ({ rows, combos, options }) => pivotRows(rows, combos, options.cell === 'confusion'
    ? { itemHeader: 'Metric', item: r => ({ key: r.metric, label: metricLabel(r) }), note: r => Object.entries(confusionOf(r)).flatMap(([h, row]) => Object.entries(row).map(([p, v]) => `${h}→${p}: ${round2(v)}`)).join(', ') || null }
    : { itemHeader: 'Item', item: r => ({ key: `${r.metric}|${r.item ?? ''}|${r.session ?? ''}`, label: `${r.item ? itemLabel(r.item) : metricLabel(r)}${r.session ? ` · ${r.session}` : ''}` }),
        note: r => { const b = num(r.extra.bias); return [b === null ? null : `bias ${round2(b)}`, r.extra.within_tolerance === true ? 'within tolerance' : null].filter(Boolean).join(' · ') || null; } }),
});
