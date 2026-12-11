import { useMemo, useState } from 'react';
import type { FilterSpec } from '../components/search-filter-bar';

export type Cell = string | number | null | undefined;
export type SearchColumn<T> = { value: (row: T) => Cell };

/** A filter matches by its plain value. Callers can supply complete choices and display labels for opaque values. */
export type FilterColumn<T> = SearchColumn<T> & {
  key: string;
  label: string;
  options?: readonly string[];
  formatOption?: (value: string) => string;
};

type Selections = Readonly<Record<string, readonly string[]>>;
const NO_FILTERS: readonly never[] = [];

/** Show a missing cell as blank text. */
export function cellText(cell: Cell): string {
  return String(cell ?? '');
}

/** Share per-cell search and multi-select filters between live tables and submitted search toolbars. */
export function useSearchFilter<T>(rows: readonly T[], searchColumns: readonly SearchColumn<T>[], filterColumns: readonly FilterColumn<T>[] = NO_FILTERS, extraText?: (row: T) => string, { initialSelections = {} }: { initialSelections?: Selections } = {}) {
  const [query, setQuery] = useState('');
  const [selections, setSelections] = useState<Selections>(initialSelections);
  const filterSpecs: FilterSpec[] = filterColumns.map(column => {
    const selected = selections[column.key] ?? [];
    const choices = column.options ?? rows.map(row => cellText(column.value(row))).filter(Boolean);
    // Keep stale selections available so users can clear them when their rows disappear.
    const options = [...new Set([...choices, ...selected])].sort((a, b) => {
      const labelA = column.formatOption?.(a) ?? a;
      const labelB = column.formatOption?.(b) ?? b;
      return labelA.localeCompare(labelB, undefined, { numeric: true });
    });
    return { key: column.key, label: column.label, options, selected, formatOption: column.formatOption, onChange: values => setSelections(previous => ({ ...previous, [column.key]: values })) };
  });
  const needle = query.trim().toLowerCase();
  const hasSelection = filterColumns.some(column => selections[column.key]?.length);
  const active = Boolean(needle) || hasSelection;
  const visible = useMemo(() => {
    if (!active) return rows;
    const containsQuery = (cell: Cell) => cellText(cell).toLowerCase().includes(needle);
    return rows.filter(row => {
      if (filterColumns.some(column => selections[column.key]?.length && !selections[column.key].includes(cellText(column.value(row))))) return false;
      return !needle || searchColumns.some(column => containsQuery(column.value(row))) || containsQuery(extraText?.(row));
    });
  }, [active, rows, needle, searchColumns, filterColumns, selections, extraText]);
  return { query, setQuery, filterSpecs, visible, active };
}
