import { useState } from 'react';
import { DataTable, type Column } from '@ds';
import { comboColor } from '../../../ui/chart';
import { ToggleChipGroup } from '../../../ui/ToggleChipGroup';
import { comboIndex, uniq } from '../helpers';
import { registerChart } from '../registry';
import type { ChartProps } from '../types';

type Metric = 'f1' | 'r' | 'p';
type Scores = Record<string, Record<Metric, number | null>>;
const METRICS = [{ value: 'f1', children: 'F1' }, { value: 'r', children: 'R' }, { value: 'p', children: 'P' }] as const;

/** Display a single agreement score by code and run, with its position on a zero-to-one scale. */
function LineAgreement({ rows, combos }: ChartProps) {
  const [metric, setMetric] = useState<Metric>('f1');
  const scores = new Map(rows.map(row => [row.combo, (row.extra.per_code ?? {}) as Scores]));
  const codes = uniq([...scores.values()].flatMap(row => Object.keys(row)));
  if (!codes.length) return <p className="chart-empty">No line-level results available</p>;
  const columns: Column<string>[] = [
    { key: 'code', header: 'Code', value: code => code },
    ...combos.map(({ combo: { combo_key: key }, letter }): Column<string> => ({
      key, header: letter, value: code => scores.get(key)?.[code]?.[metric] ?? null,
      render: code => {
        const value = scores.get(key)?.[code]?.[metric];
        return value == null ? <span className="chart-na-text">n/a</span> : <span className="chart-score">
          <span className="chart-score-track" aria-hidden="true">
            <span data-bar={key} style={{ width: `${value * 100}%`, background: comboColor(comboIndex(combos, key)) }} />
          </span>
          {value.toFixed(2)}
        </span>;
      },
    })),
  ];
  return <>
    <ToggleChipGroup single label="Agreement metric" value={[metric]} items={METRICS} onValueChange={([next]) => setMetric(next)} />
    <DataTable rows={codes} columns={columns} rowKey={code => code} ariaLabel="Line-level agreement" searchLabel="Search codes" />
  </>;
}

registerChart({ id: 'table.line-agreement', Component: LineAgreement });
