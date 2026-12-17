import { useState } from 'react';
import { Axis, CHART_COLORS, CHART_GUTTER, comboColor, comboShape, linearScale, plotBox } from '../../../ui/chart';
import { SHAPES } from '../../../ui/ComboTag';
import { ToggleChipGroup } from '../../../ui/ToggleChipGroup';
import { useReportContext } from '../context';
import { comboIndex, comboLetterOf, num, round2, uniq, usd } from '../helpers';
import { layoutLabels } from '../labelLayout';
import { registerChart } from '../registry';
import type { ChartProps } from '../types';

type AxisKey = 'turns' | 'words' | 'cost';
type Point = { id: string; combo: string; x: number; error: number; interview?: string; frontier?: boolean };
const AXES = [{ value: 'turns', children: 'Turns' }, { value: 'words', children: 'Words' }, { value: 'cost', children: 'Cost' }] as const;
const AXIS_LABELS = { turns: 'Turns in coded span', words: 'Words in coded span', cost: 'Estimated cost per run' };
const W = 640, H = 340;

/** Plot count error by coded span length or estimated run cost, using the same vertical scale for all three views. */
function ScatterXY({ rows, combos, labels }: ChartProps) {
  const { failed } = useReportContext();
  const [axis, setAxis] = useState<AxisKey>('turns');
  const cost = axis === 'cost';
  const errorLabel = cost ? 'Average count error' : 'Count error';
  const plotted = rows.filter(row => row.value !== null && !row.na && !failed.has(row.combo));
  const points = plotted.flatMap((row): Point[] => {
    if (cost && row.metric === 'frontier') {
      const error = num(row.extra.count_error);
      return error === null ? [] : [{ id: row.combo, combo: row.combo, x: row.value!, error, frontier: row.extra.status === 'points' }];
    }
    if (cost || row.metric !== 'error_vs_length' || row.session === null) return [];
    const size = num(row.extra[axis]);
    return size === null ? [] : [{ id: `${row.session}-${row.combo}`, combo: row.combo, x: size,
      error: row.value!, interview: labels[row.session] ?? row.session }];
  });
  const box = plotBox(W, H);
  const maxY = Math.max(0, ...plotted.map(r => r.metric === 'frontier' ? num(r.extra.count_error) ?? 0 : r.value!)) || 1;
  const maxX = Math.max(0, ...points.map(p => p.x)) || 1;
  const x = linearScale({ domain: [0, maxX * 1.1], range: [box.left, box.left + box.width] });
  const y = linearScale({ domain: [0, maxY * 1.15], range: [box.top + box.height, box.top] });
  const name = (key: string) => comboLetterOf(combos, key);
  const ticks = y.ticks(5);
  const frontier = points.filter(p => p.frontier).sort((a, b) => a.x - b.x);
  const step = frontier.map((p, i) => i === 0 ? `M${x(p.x)},${y(p.error)}` : `H${x(p.x)}V${y(p.error)}`).join(' ');
  const series = uniq(points.map(p => p.combo)).map(combo => ({ combo, items: points.filter(p => p.combo === combo).sort((a, b) => a.x - b.x) })).filter(({ items }) => items.length > 1);
  const pointLabels = cost ? layoutLabels(points.map(p => ({
    id: p.id, px: x(p.x), py: y(p.error), w: Math.max(10, name(p.combo).length * 8), h: 14,
  })), { left: box.left, top: box.top, right: box.left + box.width, bottom: box.top + box.height }) : [];
  return <>
    <ToggleChipGroup single label="Count error horizontal axis" value={[axis]} items={AXES} onValueChange={([next]) => setAxis(next)} />
    <p className="ui-chart-caption">{cost
      ? 'Each point shows a run’s average count error across paired interviews and its estimated cost per run.'
      : 'Each point shows one run’s count error for one interview.'}</p>
    {points.length ? <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${errorLabel} by ${AXIS_LABELS[axis].toLowerCase()}`} className="chart-svg">
      {ticks.map(t => <line key={t} x1={box.left} x2={box.left + box.width} y1={y(t)} y2={y(t)} stroke={CHART_COLORS.grid} strokeDasharray="3 4" />)}
      <Axis orientation="left" scale={y} tickValues={ticks} left={CHART_GUTTER.left} label={errorLabel} />
      <Axis orientation="bottom" scale={x} top={box.top + box.height} left={0} numTicks={5} tickFormat={cost ? amount => usd(amount) : undefined} label={AXIS_LABELS[axis]} />
      {frontier.length > 1 && <path d={step} fill="none" stroke={CHART_COLORS.primary} strokeWidth={2} strokeDasharray="5 4" />}
      {series.map(({ combo, items }) => <path key={combo} data-scatter-line={combo} d={items.map((p, i) => `${i ? 'L' : 'M'}${x(p.x)},${y(p.error)}`).join(' ')}
        fill="none" stroke={comboColor(comboIndex(combos, combo))} strokeOpacity={0.6} strokeWidth={1.5} />)}
      {points.map((point, k) => {
        const { combo, interview, error } = point;
        const index = comboIndex(combos, combo);
        const label = pointLabels[k];
        return <g key={point.id} color={comboColor(index)}>
          <g data-scatter-point={point.id} data-combo={combo} data-x={point.x} transform={`translate(${x(point.x) - 8} ${y(error) - 8}) scale(1.33)`}>
            <title>{`${interview ? `${interview}, ` : ''}${name(combo)} · ${cost ? usd(point.x) : `${point.x} ${axis}`} · ${errorLabel} ${round2(error)}`}</title>
            <path d={SHAPES[comboShape(index)]} fill="currentColor" fillOpacity={0.85} />
          </g>
          {label && <text x={label.x} y={label.y + label.h - 3} fill="currentColor" fontSize={12} fontWeight={700}>{name(combo)}</text>}
        </g>;
      })}
    </svg> : <p className="chart-empty">{cost ? 'No priced results available' : 'No coded span length results available'}</p>}
  </>;
}

registerChart({ id: 'scatter.xy', Component: ScatterXY });
