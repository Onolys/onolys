import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@ds';
import { EvalLink } from '../../CompareLink';
import { sessionLabel } from '../../sessionLabel';
import { useReportContext } from '../context';
import { fmtRow } from '../helpers';
import { registerChart } from '../registry';
import type { ChartProps, ReportRow } from '../types';

/** Show each interview's count error for every selected run, with links to its transcript. */
function InterviewError({ rows, combos, labels }: ChartProps) {
  const { failed, state } = useReportContext();
  const sessions = new Map<string, Map<string, ReportRow>>();
  for (const row of rows) {
    if (!row.session) continue;
    const runs = sessions.get(row.session) ?? new Map<string, ReportRow>();
    runs.set(row.combo, row);
    sessions.set(row.session, runs);
  }
  if (!sessions.size) return <p className="chart-empty">No results available</p>;
  return <Table className="chart-grid" aria-label="Count error by interview">
    <TableHeader><TableRow><TableHead scope="col">Interview</TableHead>
      {combos.map(({ combo, letter }) => <TableHead key={combo.combo_key} scope="col">{letter}</TableHead>)}
    </TableRow></TableHeader>
    <TableBody>{[...sessions].map(([session, runs]) => <TableRow key={session}>
      <TableHead scope="row"><EvalLink state={{ ...state, tab: 'lines', session, turn: undefined, combo: undefined, code: undefined, metric: undefined, only: undefined, rowLane: undefined, columnLane: undefined }}>{sessionLabel(labels, session)}</EvalLink></TableHead>
      {combos.map(({ combo, letter }) => {
        const row = runs.get(combo.combo_key);
        const available = row && !row.na && row.value !== null && !failed.has(combo.combo_key);
        return <TableCell key={combo.combo_key} label={letter} className={available && row.best ? 'chart-cell-best' : undefined}>
          {available ? fmtRow(row) : 'n/a'}
          {available && row.best && <span className="ui-sr"> best in row</span>}
        </TableCell>;
      })}
    </TableRow>)}</TableBody>
  </Table>;
}

registerChart({ id: 'table.interview-error', Component: InterviewError });
