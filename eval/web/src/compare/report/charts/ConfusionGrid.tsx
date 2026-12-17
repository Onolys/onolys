import { useState } from 'react';
import { Button, Select, Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@ds';
import { ALL_SESSIONS, type CompareUrlState } from '../../compareUrl';
import { HUMAN, LINE_MULTI } from '../../../constants';
import { useReportContext } from '../context';
import { orderCodes, round2 } from '../helpers';
import { registerChart } from '../registry';
import type { ChartProps } from '../types';

type Matrix = Record<string, Record<string, number>>;

/** Turn a clicked cell into the ordinary line filters: the human code and the model code, or the saved model codes when both lanes are models. */
function lineFilters(state: CompareUrlState, { rowLane, columnLane, code, metric }: Record<'rowLane' | 'columnLane' | 'code' | 'metric', string>): CompareUrlState {
  const next = { ...state, tab: 'lines', session: ALL_SESSIONS, turn: undefined, only: undefined };
  if (rowLane !== HUMAN && columnLane !== HUMAN) return { ...next, rowLane, columnLane, code, metric };
  const filters = columnLane === HUMAN ? { code: metric, metric: rowLane === HUMAN ? undefined : code } : { code, metric };
  return { ...next, rowLane: undefined, columnLane: undefined, ...filters };
}

/** Show the selected pair of code lanes and open transcript lines for any populated cell. */
function ConfusionGrid({ rows, combos }: ChartProps) {
  const { state, navigate, codes } = useReportContext();
  const [rowChoice, setRow] = useState(HUMAN);
  const [columnChoice, setColumn] = useState<string>();
  const eligible = new Set(rows.map(row => row.combo));
  const lanes = [HUMAN, ...combos.filter(({ combo }) => eligible.has(combo.combo_key)).map(({ combo }) => combo.combo_key)];
  const names = new Map([[HUMAN, 'Human'], ...combos.map(({ combo, letter }) => [combo.combo_key, letter] as const)]);
  const rowLane = lanes.includes(rowChoice) ? rowChoice : HUMAN;
  const columnLane = columnChoice && lanes.includes(columnChoice) ? columnChoice : lanes[1] ?? HUMAN;
  const matrix = (rows.find(row => row.combo === rowLane && row.item === columnLane)?.extra.matrix ?? {}) as Matrix;
  const axisCodes = orderCodes([...Object.keys(matrix), ...Object.values(matrix).flatMap(row => Object.keys(row))], codes.map(({ id }) => id));
  const options = lanes.map(key => <option key={key} value={key}>{names.get(key)}</option>);

  return <>
    <div className="chart-axis-pickers">
      <label>Rows <Select value={rowLane} onChange={event => setRow(event.target.value)}>{options}</Select></label>
      <label>Columns <Select value={columnLane} onChange={event => setColumn(event.target.value)}>{options}</Select></label>
    </div>
    {axisCodes.length > 0 ? <Table className="chart-grid chart-confusion" aria-label="Confusion grid">
      <TableHeader><TableRow><TableHead scope="col">Code</TableHead>
        {axisCodes.map(code => <TableHead key={code} scope="col">{code}</TableHead>)}
      </TableRow></TableHeader>
      <TableBody>{axisCodes.map(code => <TableRow key={code}>
        <TableHead scope="row">{code}</TableHead>
        {axisCodes.map(metric => {
          const value = matrix[code]?.[metric] ?? 0;
          const exact = value > 0 && code === metric && code !== LINE_MULTI;
          const next = lineFilters(state, { rowLane, columnLane, code, metric });
          return <TableCell key={metric} label={metric} className={exact ? 'chart-confusion-match' : undefined}>
            {value > 0 ? <Button type="button" variant="ghost" size="xs" className="chart-confusion-value"
              aria-label={`Rows ${names.get(rowLane)} ${code}, columns ${names.get(columnLane)} ${metric}, ${round2(value)}`}
              onClick={() => navigate(next)}>{round2(value)}</Button> : 0}
          </TableCell>;
        })}
      </TableRow>)}</TableBody>
    </Table> : <p className="chart-empty">No matching line-level results.</p>}
  </>;
}

registerChart({ id: 'table.confusion', Component: ConfusionGrid });
