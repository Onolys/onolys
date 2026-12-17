import { DataTable, StatusChip, type Column } from '@ds';
import { ComboTag } from '../../../ui/ComboTag';
import { useReportContext } from '../context';
import { DETECTION_COST_HINT, comboIndex, comboLetterOf, fmtRow, metricLabel, uniq } from '../helpers';
import { registerChart } from '../registry';
import type { ChartProps, ReportRow } from '../types';

interface Options { sort?: string; order?: 'asc' | 'desc' }
interface ComboRow { combo: string; cells: Map<string, ReportRow> }

const /** Pair the metric and item IDs so each score has its own column. */ colKey = (row: ReportRow) => `${row.metric}|${row.item ?? ''}`;

/** Rank runs by the requested metric, keeping failed or unscored rows at the end. */
function TableRanked({ rows, options, combos }: ChartProps<Options>) {
  const { failed, linked } = useReportContext();
  if (rows.length === 0) return <p className="chart-empty">No results available</p>;
  const headers = new Map(rows.filter(r => r.combo).map(r => [colKey(r), r]));
  const keys = uniq(rows.map(r => r.combo).filter(Boolean));
  const data: ComboRow[] = keys.map(combo => ({ combo, cells: new Map(rows.filter(r => r.combo === combo).map(r => [colKey(r), r])) }));
  const sortKey = options.sort && [...headers.keys()].find(key => key.startsWith(`${options.sort}|`));
  const direction = options.order === 'desc' ? -1 : 1;
  const score = (r: ComboRow, key: string) => {
    const cell = r.cells.get(key);
    return (linked && failed.has(r.combo)) || cell?.na ? null : cell?.value ?? null;
  };
  if (sortKey) {
    const rank = (r: ComboRow) => {
      const value = score(r, sortKey);
      return value === null || failed.has(r.combo) ? Infinity : value * direction;
    };
    data.sort((a, b) => rank(a) - rank(b));
  }
  const columns: Column<ComboRow>[] = [
    { key: 'combo', header: 'Run', value: r => comboLetterOf(combos, r.combo), render: r => <>
      <ComboTag index={comboIndex(combos, r.combo)} letter={comboLetterOf(combos, r.combo)} />
      {failed.has(r.combo) && <StatusChip tone="failed">failed</StatusChip>}
    </> },
    ...[...headers].map(([key, header]): Column<ComboRow> => ({
      key, header: metricLabel(header), value: r => score(r, key),
      render: r => {
        const cell = r.cells.get(key);
        if (!cell || score(r, key) === null) return <span className="chart-na-text" title={linked ? undefined : cell?.na?.reason}>n/a</span>;
        const detectionFailures = !linked && cell.metric === 'ops_failures' && Array.isArray(cell.extra.cell)
          ? cell.extra.cell as { count: number; code: string }[] : [];
        const value = detectionFailures.length
          ? detectionFailures.map(({ count, code }) => <span key={code}>{count} × {code}</span>)
          : <span title={cell.metric === 'detection_cost' ? DETECTION_COST_HINT : undefined}>{fmtRow(cell)}</span>;
        return <>
          {value}
          {cell.best && <span className="chart-best">★ best</span>}
        </>;
      },
    })),
  ];
  return <DataTable rows={data} columns={columns} rowKey={r => r.combo} rowTone={r => failed.has(r.combo) ? 'danger' : undefined} searchLabel="Search runs" ariaLabel="Ranked combos" />;
}

registerChart<Options>({ id: 'table.ranked', Component: TableRanked });
