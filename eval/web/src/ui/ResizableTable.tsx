import { ArrowDown, ArrowUp } from 'lucide-react';
import { useId, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow, type Column } from '@ds';
import { useTableState } from '@ds/lib/use-table-state';
import './ui.css';

/** A table column that may also name itself for screen readers when its header text is blank. */
export type ResizableColumn<T> = Column<T> & { srHeader?: string };

const MIN_PERCENT = 4;
const KEY_STEP_PERCENT = 2;
const ROW_CONTROLS = 'a, button, input, select, textarea, label, [role=checkbox], [role=menuitem], [data-no-row-click]';

/** Turn each column's "NN%" width into a number and share what is left among columns without one. */
function initialWidths(columns: readonly { width?: string }[]): number[] {
  const set = columns.map(column => column.width?.endsWith('%') ? parseFloat(column.width) : null);
  const unset = set.filter(width => width === null).length;
  const rest = Math.max(0, 100 - set.reduce<number>((sum, width) => sum + (width ?? 0), 0));
  const widths = set.map(width => width ?? rest / unset);
  const total = widths.reduce((sum, width) => sum + width, 0);
  return widths.map(width => width * 100 / total);
}

/** Move width from one column to its neighbour, so the table's total stays 100% and neither falls below the minimum. */
function shift(widths: readonly number[], index: number, neighbour: number, delta: number): number[] {
  const bounded = Math.min(Math.max(delta, MIN_PERCENT - widths[index]), widths[neighbour] - MIN_PERCENT);
  return widths.map((width, i) => i === index ? width + bounded : i === neighbour ? width - bounded : width);
}

/** Fixed-width sortable table whose columns are resized by dragging (or arrow keys on) the edge of their header; rows can be made clickable. */
export function ResizableTable<T>({ rows, columns, rowKey, ariaLabel, empty = 'No matching rows.', onRowClick, rowClickable, rowTone, onSort, footer }: {
  rows: readonly T[]; columns: readonly ResizableColumn<T>[]; rowKey: (row: T) => string; ariaLabel?: string; empty?: string;
  /** Makes the whole row clickable and keyboard-operable (Enter or Space); controls inside the row keep their own behaviour. */
  onRowClick?: (row: T) => void;
  /** Limits which rows react to `onRowClick` (default: all). Other rows are plain, not focusable and show no pointer. */
  rowClickable?: (row: T) => boolean;
  /** Tints a row, for example `danger` for a failed one. */
  rowTone?: (row: T) => 'danger' | undefined;
  /** Called whenever a header changes the sort, e.g. to load every page first. */
  onSort?: () => void;
  /** Shown under the table, right-aligned (for example a row count). */
  footer?: ReactNode;
}) {
  const tableId = useId();
  const table = useRef<HTMLTableElement>(null);
  const signature = columns.map(column => column.key).join('|');
  const [custom, setCustom] = useState<{ signature: string; widths: number[] } | null>(null);
  const widths = custom?.signature === signature ? custom.widths : initialWidths(columns);
  const drag = useRef<{ index: number; neighbour: number; startX: number; start: number[]; pixels: number } | null>(null);
  const { visible, sort, toggleSort } = useTableState(rows, columns);
  const sortBy = (key: string) => { toggleSort(key); onSort?.(); };
  const neighbourOf = (index: number) => index < columns.length - 1 ? index + 1 : index - 1;
  const resize = (index: number, start: number[], delta: number) => setCustom({ signature, widths: shift(start, index, neighbourOf(index), delta) });
  const onHandleKey = (index: number) => (event: KeyboardEvent) => {
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
    event.preventDefault();
    resize(index, widths, event.key === 'ArrowRight' ? KEY_STEP_PERCENT : -KEY_STEP_PERCENT);
  };
  const onHandleDown = (index: number) => (event: PointerEvent<HTMLElement>) => {
    event.preventDefault();
    event.currentTarget.setPointerCapture?.(event.pointerId);
    drag.current = { index, neighbour: neighbourOf(index), startX: event.clientX, start: widths, pixels: table.current?.getBoundingClientRect().width || 1 };
  };
  const onHandleMove = (event: PointerEvent<HTMLElement>) => {
    const active = drag.current;
    if (active) resize(active.index, active.start, (event.clientX - active.startX) / active.pixels * 100);
  };
  const onRowKey = (row: T) => (event: KeyboardEvent<HTMLElement>) => {
    if (event.target !== event.currentTarget || (event.key !== 'Enter' && event.key !== ' ')) return;
    event.preventDefault();
    onRowClick?.(row);
  };
  return <div className="ui-table-wrap">
    <Table ref={table} className="ui-data-table ui-resizable-table" aria-label={ariaLabel}>
      <TableHeader><TableRow>
        {columns.map((column, i) => {
          const sortable = column.sortable !== false;
          const dir = sort?.key === column.key ? sort.dir : undefined;
          return <TableHead key={column.key} id={`${tableId}-${i}`} style={{ width: `${widths[i]}%` }} aria-label={column.header || column.srHeader} className={sortable ? 'ui-th-sortable' : undefined}
            aria-sort={sortable ? dir === 'asc' ? 'ascending' : dir === 'desc' ? 'descending' : 'none' : undefined} tabIndex={sortable ? 0 : undefined}
            onClick={sortable ? () => sortBy(column.key) : undefined}
            onKeyDown={sortable ? event => { if (event.target === event.currentTarget && (event.key === 'Enter' || event.key === ' ')) { event.preventDefault(); sortBy(column.key); } } : undefined}>
            <span className="ui-th-label">{column.header}</span>
            {column.header === '' && column.srHeader ? <span className="sr-only">{column.srHeader}</span> : null}
            {sortable ? <span className="ui-sort" aria-hidden="true"><ArrowUp className={dir === 'asc' ? 'is-active' : ''} /><ArrowDown className={dir === 'desc' ? 'is-active' : ''} /></span> : null}
            {/* eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions, jsx-a11y/no-noninteractive-tabindex -- A focusable separator is the ARIA window-splitter pattern. */}
            <span role="separator" aria-orientation="vertical" tabIndex={0} className="ui-resize-handle" aria-label={`Resize ${column.header || column.srHeader || column.key} column`}
              aria-valuemin={MIN_PERCENT} aria-valuemax={100 - MIN_PERCENT} aria-valuenow={Math.round(widths[i])}
              onClick={event => event.stopPropagation()} onKeyDown={event => { event.stopPropagation(); onHandleKey(i)(event); }}
              onPointerDown={onHandleDown(i)} onPointerMove={onHandleMove} onPointerUp={() => { drag.current = null; }} onPointerCancel={() => { drag.current = null; }} />
          </TableHead>;
        })}
      </TableRow></TableHeader>
      <TableBody>
        {visible.map(row => { const clickable = Boolean(onRowClick) && (rowClickable?.(row) ?? true); return <TableRow key={rowKey(row)} className={[clickable && 'cursor-pointer', rowTone?.(row) && `ui-row-${rowTone(row)}`].filter(Boolean).join(' ') || undefined} tabIndex={clickable ? 0 : undefined}
          onClick={clickable ? event => { if (!(event.target instanceof Element && event.target.closest(ROW_CONTROLS))) onRowClick!(row); } : undefined}
          onKeyDown={clickable ? onRowKey(row) : undefined}>
          {columns.map((column, i) => {
            const value = column.value(row);
            return <TableCell key={column.key} label={column.header} headers={`${tableId}-${i}`} title={value == null || value === '' ? undefined : String(value)}>
              <span className="ui-cell">{column.render ? column.render(row) : value}</span>
            </TableCell>;
          })}
        </TableRow>; })}
        {visible.length === 0 ? <TableRow className="ui-table-empty"><TableCell colSpan={columns.length}>{empty}</TableCell></TableRow> : null}
      </TableBody>
    </Table>
    {footer ? <div className="ui-table-footer">{footer}</div> : null}
  </div>;
}
