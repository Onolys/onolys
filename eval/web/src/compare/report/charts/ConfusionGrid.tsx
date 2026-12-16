import { useState } from 'react';
import { Button, Select, Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@ds';
import { ALL_SESSIONS, type CompareUrlState } from '../../compareUrl';
import { HUMAN, LINE_MULTI } from '../../../constants';
import { useReportContext } from '../context';
import { round2, uniq } from '../helpers';
import { registerChart } from '../registry';
import type { ChartProps } from '../types';

type Matrix = Record<string, Record<string, number>>;

/** Show the selected pair of code lanes and open transcript lines for any populated cell. */
function ConfusionGrid({ rows, combos }: ChartProps) {
  const { state, navigate } = useReportContext();
  const [rowChoice, setRow] = useState(HUMAN);
  const [columnChoice, setColumn] = useState<string>();
  const eligible = new Set(rows.map(row => row.combo));
  const lanes = [HUMAN, ...combos.filter(({ combo }) => eligible.has(combo.combo_key)).map(({ combo }) => combo.combo_key)];
  const names = new Map([[HUMAN, 'Human'], ...combos.map(({ combo, letter }) => [combo.combo_key, letter] as const)]);
  const rowLane = lanes.includes(rowChoice) ? rowChoice : HUMAN;
  const columnLane = columnChoice && lanes.includes(columnChoice) ? columnChoice : lanes[1] ?? HUMAN;
  const matrix = (rows.find(row => row.combo === rowLane && row.item === columnLane)?.extra.matrix ?? {}) as Matrix;
  const rowCodes = Object.keys(matrix);
  const columnCodes = uniq(Object.values(matrix).flatMap(row => Object.keys(row)));
  const options = lanes.map(key => <option key={key} value={key}>{names.get(key)}</option>);

  return <>
    <div className="chart-axis-pickers">
      <label>Rows <Select value={rowLane} onChange={event => setRow(event.target.value)}>{options}</Select></label>
      <label>Columns <Select value={columnLane} onChange={event => setColumn(event.target.value)}>{options}</Select></label>
    </div>
    {rowCodes.length > 0 ? <Table className="chart-grid chart-confusion" aria-label="Confusion grid">
      <TableHeader><TableRow><TableHead scope="col">Code</TableHead>
        {columnCodes.map(code => <TableHead key={code} scope="col">{code}</TableHead>)}
      </TableRow></TableHeader>
      <TableBody>{rowCodes.map(code => <TableRow key={code}>
        <TableHead scope="row">{code}</TableHead>
        {columnCodes.map(metric => {
          const value = matrix[code][metric] ?? 0;
          const exact = value > 0 && code === metric && code !== LINE_MULTI;
          const next: CompareUrlState = { ...state, tab: 'lines', session: ALL_SESSIONS,
            rowLane, columnLane, code, metric, combo: undefined, turn: undefined, only: undefined };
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
