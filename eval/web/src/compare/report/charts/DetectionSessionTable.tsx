import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@ds';
import { fmtRow } from '../helpers';
import { registerChart } from '../registry';
import type { ChartProps, ReportRow } from '../types';

interface Options { cost?: boolean }

/** Collapse agreeing labels and preserve repeat order when the model's answers differ. */
function predictionText(labels: unknown): string {
  if (!Array.isArray(labels) || !labels.length || !labels.every(label => label === 'clinician' || label === 'client')) return 'n/a';
  return labels.every(label => label === labels[0]) ? labels[0] : labels.join(', ');
}

/** Compare detection labels or average repeat costs across the selected runs for each session. */
function DetectionSessionTable({ rows, options, combos, labels }: ChartProps<Options>) {
  const { cost = false } = options;
  const sessions = new Map<string, Map<string, ReportRow>>();
  for (const row of rows) {
    if (!row.session) continue;
    const models = sessions.get(row.session) ?? new Map<string, ReportRow>();
    models.set(row.combo, row);
    sessions.set(row.session, models);
  }
  return <Table className="chart-grid" aria-label={cost ? 'Cost by session' : 'Per session'}>
    <TableHeader><TableRow>
      <TableHead>Session</TableHead>
      {!cost && <TableHead>Human</TableHead>}
      {combos.map(({ combo, label }) => <TableHead key={combo.combo_key}>{label}</TableHead>)}
    </TableRow></TableHeader>
    <TableBody>
      {[...sessions].map(([session, models]) => <TableRow key={session}>
        <TableHead scope="row">{labels[session] ?? session}</TableHead>
        {!cost && <TableCell label="Human">clinician</TableCell>}
        {combos.map(({ combo, label }) => {
          const row = models.get(combo.combo_key);
          const text = row && !row.na ? (cost ? fmtRow(row) : predictionText(row.extra.labels)) : 'n/a';
          return <TableCell key={combo.combo_key} label={label} title={cost ? row?.na?.reason : undefined}>{text}</TableCell>;
        })}
      </TableRow>)}
      {!sessions.size && <TableRow>
        <TableCell colSpan={combos.length + (cost ? 1 : 2)}>No results available</TableCell>
      </TableRow>}
    </TableBody>
  </Table>;
}

registerChart<Options>({ id: 'table.detection-session', Component: DetectionSessionTable, standalone: true });
