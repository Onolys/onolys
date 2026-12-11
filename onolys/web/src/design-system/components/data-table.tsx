import { ArrowDown, ArrowUp } from "lucide-react";
import { useId, useRef, useState, useSyncExternalStore, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import { KEY_STEP_PERCENT, MIN_PERCENT, TABLE_HIDE_LOW_COLUMNS } from "../constants";
import type { Cell } from "../lib/use-search-filter";
import { useTableState, type SortDir } from "../lib/use-table-state";
import { Badge } from "../ui/badge";
import { Table, TableHeader, TableBody, TableRow, TableHead, TableCell } from "../ui/table";
import { SearchFilterBar } from "./search-filter-bar";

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
  /** Reduce horizontal padding for a narrow column containing controls. */
  compact?: boolean;
};

/** Observe the same viewport breakpoint that hides low-priority cells in the table layout. */
function subscribeToColumnVisibility(onChange: () => void) {
  const query = window.matchMedia?.(TABLE_HIDE_LOW_COLUMNS);
  query?.addEventListener('change', onChange);
  return () => query?.removeEventListener('change', onChange);
}

/** Read column visibility initially and after a responsive layout change. */
function hideLowColumns() {
  return window.matchMedia?.(TABLE_HIDE_LOW_COLUMNS).matches ?? false;
}

const ROW_CONTROLS = "a, button, input, select, textarea, label, [role=checkbox], [role=menuitem], [data-no-row-click]";

/** Turn each column's "NN%" width into a number and share what is left among columns without one, so the total is 100. */
function initialWidths(columns: readonly { width?: string }[]): number[] {
  const set = columns.map((c) => (c.width?.endsWith("%") ? parseFloat(c.width) : null));
  const unset = set.filter((w) => w === null).length;
  const rest = Math.max(0, 100 - set.reduce<number>((sum, w) => sum + (w ?? 0), 0));
  const widths = set.map((w) => w ?? rest / unset);
  const total = widths.reduce((sum, w) => sum + w, 0);
  return widths.map((w) => total ? (w * 100) / total : 100 / columns.length);
}

/** Move width from one column to its neighbour, so the table's total stays 100% and neither falls below the minimum. */
function shift(widths: readonly number[], index: number, neighbour: number, delta: number): number[] {
  const min = Math.min(MIN_PERCENT, widths[index]);
  const neighbourMin = Math.min(MIN_PERCENT, widths[neighbour]);
  const bounded = Math.min(Math.max(delta, min - widths[index]), widths[neighbour] - neighbourMin);
  return widths.map((w, i) => (i === index ? w + bounded : i === neighbour ? w - bounded : w));
}

/** Apply the same column layout to its heading and cells. */
function columnClass<T>(column: Column<T>) {
  return [column.priority === "low" && "ui-col-low", column.compact && "ui-col-compact"].filter(Boolean).join(" ");
}

const /** Translate sort direction to the ARIA vocabulary, including the unsorted state. */ ariaSort = (dir: SortDir | undefined) => (dir === "asc" ? "ascending" : dir === "desc" ? "descending" : "none");

/** Fixed-layout, searchable, sortable table. Headers are plain th (no buttons); no horizontal scroll: cells wrap/ellipsize with a title, low-priority columns hide, and below 760px rows stack into cards. */
export function DataTable<T>({ rows, columns, rowKey, rowId, rowTone, searchLabel = "Search", empty = "No matching rows.", ariaLabel, searchThreshold = 10, wrapCells = false, stickyHeader = false, resizable = false, onRowClick, rowClickable, onSort, footer }: {
  rows: readonly T[]; columns: readonly Column<T>[]; rowKey: (row: T) => string;
  /** Optional DOM id for each row, so callers can scroll to and highlight one. */
  rowId?: (row: T) => string;
  /** Let cell text wrap instead of truncating (reading tables such as transcripts). */
  wrapCells?: boolean;
  /** Keep the header row visible while the surrounding container scrolls vertically. */
  stickyHeader?: boolean;
  rowTone?: (row: T) => RowTone | undefined; searchLabel?: string; empty?: string; ariaLabel?: string;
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
  const { visible, query, setQuery, sort, toggleSort } = useTableState(rows, columns);
  const showSearch = rows.length > searchThreshold || query !== "";
  const hideLow = useSyncExternalStore(subscribeToColumnVisibility, hideLowColumns, () => false);
  const sortBy = (key: string) => { toggleSort(key); onSort?.(); };
  const onKey = (key: string) => (e: KeyboardEvent) => {
    if (e.target === e.currentTarget && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); sortBy(key); }
  };
  const signature = columns.map((c) => c.key).join("|");
  const [custom, setCustom] = useState<{ signature: string; widths: number[] } | null>(null);
  const widths = custom?.signature === signature ? custom.widths : initialWidths(columns);
  const visibleIndices = columns.flatMap((column, i) => hideLow && column.priority === "low" ? [] : [i]);
  const visibleTotal = visibleIndices.reduce((total, index) => total + widths[index], 0);
  const scale = visibleTotal > 0 ? 100 / visibleTotal : 1;
  const drag = useRef<{ index: number; neighbour: number; signature: string; startX: number; start: number[]; unitsPerPixel: number } | null>(null);
  const layoutSignature = `${signature}:${visibleIndices.join(',')}`;
  const resize = (index: number, neighbour: number, start: number[], delta: number) => setCustom({ signature, widths: shift(start, index, neighbour, delta) });
  const onHandleKey = (index: number, neighbour: number) => (e: KeyboardEvent) => {
    e.stopPropagation();
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    const direction = index < neighbour ? 1 : -1;
    resize(index, neighbour, widths, (e.key === "ArrowRight" ? direction : -direction) * KEY_STEP_PERCENT / scale);
  };
  const onHandleDown = (index: number, neighbour: number) => (e: PointerEvent<HTMLElement>) => {
    e.preventDefault();
    e.currentTarget.setPointerCapture?.(e.pointerId);
    const pixels = table.current?.getBoundingClientRect().width || 1;
    const direction = index < neighbour ? 1 : -1;
    drag.current = { index, neighbour, signature: layoutSignature, startX: e.clientX, start: widths, unitsPerPixel: direction * visibleTotal / pixels };
  };
  const onHandleMove = (e: PointerEvent<HTMLElement>) => {
    const active = drag.current;
    if (active?.signature === layoutSignature) resize(active.index, active.neighbour, active.start, (e.clientX - active.startX) * active.unitsPerPixel);
  };
  const finishDrag = () => { drag.current = null; };
  const onRowKey = (row: T) => (e: KeyboardEvent<HTMLElement>) => {
    if (e.target !== e.currentTarget || (e.key !== "Enter" && e.key !== " ")) return;
    e.preventDefault();
    onRowClick?.(row);
  };
  return <div className="ui-table-wrap">
    {showSearch && <SearchFilterBar mode="live" label={searchLabel} placeholder={searchLabel} query={query} onSearch={setQuery} />}
    <Table ref={table} className={`ui-data-table${resizable ? " ui-resizable-table" : ""}${wrapCells ? " ui-table-wrap-cells" : ""}${stickyHeader ? " ui-table-sticky" : ""}`} aria-label={ariaLabel}>
      <TableHeader><TableRow>
        {columns.map((c, i) => {
          const sortable = c.sortable !== false;
          const dir = sort?.key === c.key ? sort.dir : undefined;
          const position = visibleIndices.indexOf(i);
          const neighbour = position >= 0 ? visibleIndices[position + 1] ?? visibleIndices[position - 1] : undefined;
          const width = resizable ? `${widths[i] * (position >= 0 ? scale : 1)}%` : c.width;
          return <TableHead key={c.key} id={`${tableId}-${i}`} style={width ? { width } : undefined} className={`${columnClass(c)}${sortable ? " ui-th-sortable" : ""}`}
            aria-label={resizable ? c.header || c.srHeader : undefined} aria-sort={sortable ? ariaSort(dir) : undefined} tabIndex={sortable ? 0 : undefined}
            onClick={sortable ? () => sortBy(c.key) : undefined} onKeyDown={sortable ? onKey(c.key) : undefined}>
            <span className="ui-th-label">{c.header}</span>
            {c.header === "" && c.srHeader ? <span className="sr-only">{c.srHeader}</span> : null}
            {sortable ? <span className="ui-sort" aria-hidden="true">
              <ArrowUp className={dir === "asc" ? "is-active" : ""} /><ArrowDown className={dir === "desc" ? "is-active" : ""} />
            </span> : null}
            {resizable && neighbour !== undefined ? (
              // A focusable separator is the ARIA window-splitter pattern.
              // eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions, jsx-a11y/no-noninteractive-tabindex
              <span role="separator" aria-orientation="vertical" tabIndex={0} className="ui-resize-handle" data-edge={i < neighbour ? "right" : "left"} aria-label={`Resize ${c.header || c.srHeader || c.key} column`}
                aria-valuemin={Math.round(Math.min(MIN_PERCENT, widths[i]) * scale)}
                aria-valuemax={Math.round((widths[i] + widths[neighbour] - Math.min(MIN_PERCENT, widths[neighbour])) * scale)}
                aria-valuenow={Math.round(widths[i] * scale)}
                onClick={(e) => e.stopPropagation()} onKeyDown={onHandleKey(i, neighbour)}
                onPointerDown={onHandleDown(i, neighbour)} onPointerMove={onHandleMove} onPointerUp={finishDrag} onPointerCancel={finishDrag} onLostPointerCapture={finishDrag} />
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
              return <TableCell key={c.key} label={c.header} headers={`${tableId}-${i}`} title={title} className={columnClass(c)}>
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
