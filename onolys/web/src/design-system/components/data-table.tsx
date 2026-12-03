import { ArrowDown, ArrowUp, Search } from "lucide-react";
import { useId, type KeyboardEvent, type ReactNode } from "react";
import { useTableState, type Cell, type SortDir } from "../lib/use-table-state";
import { Badge } from "../ui/badge";
import { Table, TableHeader, TableBody, TableRow, TableHead, TableCell } from "../ui/table";

export type RowTone = "danger";
export type Column<T> = {
  key: string;
  header: string;
  /** Required plain value: used for sorting, search and the full-value tooltip, even when `render` is given. */
  value: (row: T) => Cell;
  /** Custom cell content; falls back to `value`. */
  render?: (row: T) => ReactNode;
  sortable?: boolean;
  /** "low" columns are hidden at medium widths so the table never needs a horizontal scrollbar. */
  priority?: "low";
  /** Optional CSS width for the column (fixed layout), e.g. "16%". */
  width?: string;
};

const /** Translate sort direction to the ARIA vocabulary, including the unsorted state. */ ariaSort = (dir: SortDir | undefined) => (dir === "asc" ? "ascending" : dir === "desc" ? "descending" : "none");

/** Fixed-layout, searchable, sortable table. Headers are plain th (no buttons); no horizontal scroll: cells wrap/ellipsize with a title, low-priority columns hide, and below 760px rows stack into cards. */
export function DataTable<T>({ rows, columns, rowKey, rowId, rowTone, filters, searchLabel = "Search", empty = "No matching rows.", ariaLabel, searchThreshold = 10, wrapCells = false, stickyHeader = false }: {
  rows: readonly T[]; columns: readonly Column<T>[]; rowKey: (row: T) => string;
  /** Optional DOM id for each row, so callers can scroll to and highlight one. */
  rowId?: (row: T) => string;
  /** Let cell text wrap instead of truncating (reading tables such as transcripts). */
  wrapCells?: boolean;
  /** Keep the header row visible while the surrounding container scrolls vertically. */
  stickyHeader?: boolean;
  rowTone?: (row: T) => RowTone | undefined; filters?: ReactNode | ((ctl: { setFilter: (fn: ((row: T) => boolean) | null) => void }) => ReactNode); searchLabel?: string; empty?: string; ariaLabel?: string;
  /** The search box shows only when there are more rows than this (default 10). Use 0 to always show it, Infinity to never show it. */
  searchThreshold?: number;
}) {
  const tableId = useId();
  const { visible, search, setSearch, sort, toggleSort, setFilter } = useTableState(rows, columns);
  const showSearch = rows.length > searchThreshold || search !== "";
  const onKey = (key: string) => (e: KeyboardEvent) => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggleSort(key); }
  };
  return <div className="ui-table-wrap">
    {showSearch || filters ? <div className="ui-table-toolbar">
      {showSearch ? <label className="ui-table-search"><Search aria-hidden="true" />
        <input type="search" value={search} placeholder={searchLabel} aria-label={searchLabel} onChange={(e) => setSearch(e.target.value)} />
      </label> : null}
      {filters ? <div className="ui-table-filters">{typeof filters === "function" ? filters({ setFilter }) : filters}</div> : null}
    </div> : null}
    <Table className={`ui-data-table${wrapCells ? " ui-table-wrap-cells" : ""}${stickyHeader ? " ui-table-sticky" : ""}`} aria-label={ariaLabel}>
      <TableHeader><TableRow>
        {columns.map((c, i) => {
          const sortable = c.sortable !== false;
          const dir = sort?.key === c.key ? sort.dir : undefined;
          return <TableHead key={c.key} id={`${tableId}-${i}`} style={c.width ? { width: c.width } : undefined} className={`${c.priority === "low" ? "ui-col-low " : ""}${sortable ? "ui-th-sortable" : ""}`}
            aria-sort={sortable ? ariaSort(dir) : undefined} tabIndex={sortable ? 0 : undefined}
            onClick={sortable ? () => toggleSort(c.key) : undefined} onKeyDown={sortable ? onKey(c.key) : undefined}>
            <span className="ui-th-label">{c.header}</span>
            {sortable ? <span className="ui-sort" aria-hidden="true">
              <ArrowUp className={dir === "asc" ? "is-active" : ""} /><ArrowDown className={dir === "desc" ? "is-active" : ""} />
            </span> : null}
          </TableHead>;
        })}
      </TableRow></TableHeader>
      <TableBody>
        {visible.map((row) => {
          const tone = rowTone?.(row);
          return <TableRow key={rowKey(row)} id={rowId?.(row)} className={tone ? `ui-row-${tone}` : undefined}>
            {columns.map((c, i) => {
              const v = c.value(row);
              const title = v == null || v === "" ? undefined : String(v);
              return <TableCell key={c.key} label={c.header} headers={`${tableId}-${i}`} title={title} className={c.priority === "low" ? "ui-col-low" : undefined}>
                <span className="ui-cell">{c.render ? c.render(row) : typeof v === "number" ? <Badge variant="outline" className="ui-table-value">{v}</Badge> : v}</span>
              </TableCell>;
            })}
          </TableRow>;
        })}
        {visible.length === 0 ? <TableRow className="ui-table-empty"><TableCell colSpan={columns.length}>{empty}</TableCell></TableRow> : null}
      </TableBody>
    </Table>
  </div>;
}
