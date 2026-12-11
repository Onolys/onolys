import { useState } from 'react';
import type { FilterSpec } from '../components/search-filter-bar';
import type { Cell } from './use-table-state';

/** One multi-select filter: its key and label, and the plain value of a row that its options are built from and matched against. */
export type FilterColumn<T> = { key: string; label: string; value: (row: T) => Cell };

const /** Show a missing cell as blank text. */ text = (cell: Cell) => String(cell ?? '');

/** Hold the search query and multi-select filters for a list of rows, build the filter specs for `SearchFilterBar`, and return the rows that match. Options are the distinct row values plus anything still selected, so a selection whose rows have changed can still be unchecked. */
export function useSearchFilter<T>(rows: readonly T[], searchColumns: readonly { value: (row: T) => Cell }[], filterColumns: readonly FilterColumn<T>[], extraText?: (row: T) => string) {
  const [query, setQuery] = useState('');
  const [selections, setSelections] = useState<Record<string, string[]>>({});
  const filterSpecs: FilterSpec[] = filterColumns.map(column => {
    const selected = selections[column.key] ?? [];
    const options = [...new Set([...rows.map(row => text(column.value(row))).filter(Boolean), ...selected])].sort((x, y) => x.localeCompare(y, undefined, { numeric: true }));
    return { key: column.key, label: column.label, options, selected, onChange: values => setSelections(previous => ({ ...previous, [column.key]: values })) };
  });
  const needle = query.trim().toLocaleLowerCase();
  const visible = rows.filter(row => {
    if (filterColumns.some(column => selections[column.key]?.length && !selections[column.key].includes(text(column.value(row))))) return false;
    return !needle || [...searchColumns.map(column => text(column.value(row))), extraText?.(row) ?? ''].join(' ').toLocaleLowerCase().includes(needle);
  });
  const active = Boolean(needle) || Object.values(selections).some(values => values.length > 0);
  return { query, setQuery, filterSpecs, visible, active };
}
