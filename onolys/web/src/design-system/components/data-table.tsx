import { ArrowDown, ArrowUp, Search } from "lucide-react";
import { useId, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import { useTableState, type Cell, type SortDir } from "../lib/use-table-state";
import { Badge } from "../ui/badge";
import { Table, TableHeader, TableBody, TableRow, TableHead, TableCell } from "../ui/table";

export type RowTone = "danger";
export type Column<T> = {
  key: string;
  header: string;
  /** Names a column whose `header` is blank (for example a select-box column) for screen readers and its resize handle. */
  srHeader?: string;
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

const MIN_PERCENT = 4;
const KEY_STEP_PERCENT = 2;
const ROW_CONTROLS = "a, button, input, select, textarea, label, [role=checkbox], [role=menuitem], [data-no-row-click]";

/** Turn each column's "NN%" width into a number and share what is left among columns without one, so the total is 100. */
function initialWidths(columns: readonly { width?: string }[]): number[] {
  const set = columns.map((c) => (c.width?.endsWith("%") ? parseFloat(c.width) : null));
  const unset = set.filter((w) => w === null).length;
  const rest = Math.max(0, 100 - set.reduce<number>((sum, w) => sum + (w ?? 0), 0));
  const widths = set.map((w) => w ?? rest / unset);
  const total = widths.reduce((sum, w) => sum + w, 0);
  return widths.map((w) => (w * 100) / total);
}

/** Move width from one column to its neighbour, so the table's total stays 100% and neither falls below the minimum. */
function shift(widths: readonly number[], index: number, neighbour: number, delta: number): number[] {
  const bounded = Math.min(Math.max(delta, MIN_PERCENT - widths[index]), widths[neighbour] - MIN_PERCENT);
  return widths.map((w, i) => (i === index ? w + bounded : i === neighbour ? w - bounded : w));
}

const /** Translate sort direction to the ARIA vocabulary, including the unsorted state. */ ariaSort = (dir: SortDir | undefined) => (dir === "asc" ? "ascending" : dir === "desc" ? "descending" : "none");

/** Fixed-layout, searchable, sortable table. Headers are plain th (no buttons); no horizontal scroll: cells wrap/ellipsize with a title, low-priority columns hide, and below 760px rows stack into cards. */
export function DataTable<T>({ rows, columns, rowKey, rowId, rowTone, filters, searchLabel = "Search", empty = "No matching rows.", ariaLabel, searchThreshold = 10, wrapCells = false, stickyHeader = false, resizable = false, onRowClick, rowClickable, onSort, footer }: {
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
  /** Lets users drag (or press the arrow keys on) the edge of a header to resize columns; the total width stays fixed and `width` percentages are the starting point. */
  resizable?: boolean;
  /** Makes the whole row clickable and keyboard-operable (Enter or Space); controls inside the row keep their own behaviour. */
  onRowClick?: (row: T) => void;
  /** Limits which rows react to `onRowClick` (default: all). Other rows are plain, not focusable and show no pointer. */
  rowClickable?: (row: T) => boolean;
  /** Called whenever a header changes the sort, e.g. to load every page first. */
  onSort?: () => void;
  /** Shown under the table, right-aligned (for example a row count). */
  footer?: ReactNode;
}) {
  const tableId = useId();
  const table = useRef<HTMLTableElement>(null);
  const { visible, search, setSearch, sort, toggleSort, setFilter } = useTableState(rows, columns);
  const showSearch = rows.length > searchThreshold || search !== "";
  const sortBy = (key: string) => { toggleSort(key); onSort?.(); };
  const onKey = (key: string) => (e: KeyboardEvent) => {
    if (e.target === e.currentTarget && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); sortBy(key); }
  };
  const signature = columns.map((c) => c.key).join("|");
  const [custom, setCustom] = useState<{ signature: string; widths: number[] } | null>(null);
  const widths = custom?.signature === signature ? custom.widths : initialWidths(columns);
  const drag = useRef<{ index: number; neighbour: number; startX: number; start: number[]; pixels: number } | null>(null);
  const neighbourOf = (index: number) => (index < columns.length - 1 ? index + 1 : index - 1);
  const resize = (index: number, start: number[], delta: number) => setCustom({ signature, widths: shift(start, index, neighbourOf(index), delta) });
  const onHandleKey = (index: number) => (e: KeyboardEvent) => {
    e.stopPropagation();
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    resize(index, widths, e.key === "ArrowRight" ? KEY_STEP_PERCENT : -KEY_STEP_PERCENT);
  };
  const onHandleDown = (index: number) => (e: PointerEvent<HTMLElement>) => {
    e.preventDefault();
    e.currentTarget.setPointerCapture?.(e.pointerId);
    drag.current = { index, neighbour: neighbourOf(index), startX: e.clientX, start: widths, pixels: table.current?.getBoundingClientRect().width || 1 };
  };
  const onHandleMove = (e: PointerEvent<HTMLElement>) => {
    const active = drag.current;
    if (active) resize(active.index, active.start, ((e.clientX - active.startX) / active.pixels) * 100);
  };
  const onRowKey = (row: T) => (e: KeyboardEvent<HTMLElement>) => {
    if (e.target !== e.currentTarget || (e.key !== "Enter" && e.key !== " ")) return;
    e.preventDefault();
    onRowClick?.(row);
  };
  return <div className="ui-table-wrap">
    {showSearch || filters ? <div className="ui-table-toolbar">
      {showSearch ? <label className="ui-table-search"><Search aria-hidden="true" />
        <input type="search" value={search} placeholder={searchLabel} aria-label={searchLabel} onChange={(e) => setSearch(e.target.value)} />
      </label> : null}
      {filters ? <div className="ui-table-filters">{typeof filters === "function" ? filters({ setFilter }) : filters}</div> : null}
    </div> : null}
    <Table ref={table} className={`ui-data-table${resizable ? " ui-resizable-table" : ""}${wrapCells ? " ui-table-wrap-cells" : ""}${stickyHeader ? " ui-table-sticky" : ""}`} aria-label={ariaLabel}>
      <TableHeader><TableRow>
        {columns.map((c, i) => {
          const sortable = c.sortable !== false;
          const dir = sort?.key === c.key ? sort.dir : undefined;
          return <TableHead key={c.key} id={`${tableId}-${i}`} style={resizable ? { width: `${widths[i]}%` } : c.width ? { width: c.width } : undefined} className={`${c.priority === "low" ? "ui-col-low " : ""}${sortable ? "ui-th-sortable" : ""}`}
            aria-label={resizable ? c.header || c.srHeader : undefined} aria-sort={sortable ? ariaSort(dir) : undefined} tabIndex={sortable ? 0 : undefined}
            onClick={sortable ? () => sortBy(c.key) : undefined} onKeyDown={sortable ? onKey(c.key) : undefined}>
            <span className="ui-th-label">{c.header}</span>
            {c.header === "" && c.srHeader ? <span className="sr-only">{c.srHeader}</span> : null}
            {sortable ? <span className="ui-sort" aria-hidden="true">
              <ArrowUp className={dir === "asc" ? "is-active" : ""} /><ArrowDown className={dir === "desc" ? "is-active" : ""} />
            </span> : null}
            {resizable ? (
              // A focusable separator is the ARIA window-splitter pattern.
              // eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions, jsx-a11y/no-noninteractive-tabindex
              <span role="separator" aria-orientation="vertical" tabIndex={0} className="ui-resize-handle" aria-label={`Resize ${c.header || c.srHeader || c.key} column`}
                aria-valuemin={MIN_PERCENT} aria-valuemax={100 - MIN_PERCENT} aria-valuenow={Math.round(widths[i])}
                onClick={(e) => e.stopPropagation()} onKeyDown={onHandleKey(i)}
                onPointerDown={onHandleDown(i)} onPointerMove={onHandleMove} onPointerUp={() => { drag.current = null; }} onPointerCancel={() => { drag.current = null; }} />
            ) : null}
          </TableHead>;
        })}
      </TableRow></TableHeader>
      <TableBody>
        {visible.map((row) => {
          const tone = rowTone?.(row);
          const clickable = Boolean(onRowClick) && (rowClickable?.(row) ?? true);
          return <TableRow key={rowKey(row)} id={rowId?.(row)} className={[clickable && "cursor-pointer", tone && `ui-row-${tone}`].filter(Boolean).join(" ") || undefined}
            tabIndex={clickable ? 0 : undefined} onKeyDown={clickable ? onRowKey(row) : undefined}
            onClick={clickable ? (e) => { if (!(e.target instanceof Element && e.target.closest(ROW_CONTROLS))) onRowClick!(row); } : undefined}>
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
    {footer ? <div className="ui-table-footer">{footer}</div> : null}
  </div>;
}
