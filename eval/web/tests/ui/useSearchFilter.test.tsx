// @vitest-environment jsdom
import { act, renderHook } from '@testing-library/react';
import { expect, it } from 'vitest';
import { useSearchFilter, type FilterColumn } from '@/ui/useSearchFilter';

type Row = { id: string; model: string; status: string; note: string };
const rows: Row[] = [
  { id: 'a', model: 'claude', status: 'done', note: 'Alpha' },
  { id: 'b', model: 'gemini', status: 'running', note: 'Beta' },
  { id: 'c', model: 'claude', status: 'running', note: 'Gamma' },
];
const searchColumns = [{ value: (row: Row) => row.model }, { value: (row: Row) => row.status }];
const filterColumns: FilterColumn<Row>[] = [
  { key: 'model', label: 'Model', value: row => row.model },
  { key: 'status', label: 'Status', value: row => row.status },
];
const hook = (data: readonly Row[], extraText?: (row: Row) => string) => renderHook(({ rows: current }) => useSearchFilter(current, searchColumns, filterColumns, extraText), { initialProps: { rows: data } });
const spec = (view: ReturnType<typeof hook>, key: string) => view.result.current.filterSpecs.find(filter => filter.key === key)!;

it('offers the sorted distinct values of every filter column and shows every row until something is chosen', () => {
  const view = hook(rows);
  expect(view.result.current.filterSpecs.map(filter => [filter.key, filter.label])).toEqual([['model', 'Model'], ['status', 'Status']]);
  expect(spec(view, 'model').options).toEqual(['claude', 'gemini']);
  expect(spec(view, 'status').options).toEqual(['done', 'running']);
  expect(view.result.current.visible).toEqual(rows);
  expect(view.result.current.active).toBe(false);
});

it('combines selections with OR inside a filter and AND across filters', () => {
  const view = hook(rows);
  act(() => spec(view, 'model').onChange(['claude']));
  expect(view.result.current.visible.map(row => row.id)).toEqual(['a', 'c']);
  act(() => spec(view, 'status').onChange(['running']));
  expect(view.result.current.visible.map(row => row.id)).toEqual(['c']);
  act(() => spec(view, 'model').onChange(['claude', 'gemini']));
  expect(view.result.current.visible.map(row => row.id)).toEqual(['b', 'c']);
  expect(view.result.current.active).toBe(true);
});

it('keeps a selected value in the options after no row has it, so it can be unchecked', () => {
  const view = hook(rows);
  act(() => spec(view, 'status').onChange(['running']));
  view.rerender({ rows: rows.map(row => ({ ...row, status: 'done' })) });
  expect(spec(view, 'status').options).toEqual(['done', 'running']);
  expect(spec(view, 'status').selected).toEqual(['running']);
  expect(view.result.current.visible).toEqual([]);
  act(() => spec(view, 'status').onChange([]));
  expect(spec(view, 'status').options).toEqual(['done']);
  expect(view.result.current.visible).toHaveLength(3);
});

it('searches the search columns and any extra text, case-insensitively, and an empty query shows everything', () => {
  const view = hook(rows, row => row.note);
  act(() => view.result.current.setQuery(' GEMINI '));
  expect(view.result.current.visible.map(row => row.id)).toEqual(['b']);
  act(() => view.result.current.setQuery('gamma'));
  expect(view.result.current.visible.map(row => row.id)).toEqual(['c']);
  expect(view.result.current.active).toBe(true);
  act(() => view.result.current.setQuery(''));
  expect(view.result.current.visible).toEqual(rows);
});
