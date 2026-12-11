// @vitest-environment jsdom
import { act, renderHook } from '@testing-library/react';
import { expect, it } from 'vitest';
import { useSearchFilter, type FilterColumn } from '@ds';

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
const spec = (view: Pick<ReturnType<typeof hook>, 'result'>, key: string) => view.result.current.filterSpecs.find(filter => filter.key === key)!;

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


it('keeps a query inside a single cell, including extra searchable text', () => {
  const view = hook(rows, row => row.note);
  act(() => view.result.current.setQuery('claude done'));
  expect(view.result.current.visible).toEqual([]);
  act(() => view.result.current.setQuery('done alpha'));
  expect(view.result.current.visible).toEqual([]);
});

it('starts with supplied selections and keeps user changes across later pages', () => {
  const filters = [{ ...filterColumns[0], options: ['opus', 'gemini', 'claude'] }];
  const view = renderHook(({ rows: current }: { rows: readonly Row[] }) => useSearchFilter(current, searchColumns, filters, undefined, { initialSelections: { model: ['claude'] } }), { initialProps: { rows: rows.slice(0, 1) } });
  expect(spec(view, 'model').options).toEqual(['claude', 'gemini', 'opus']);
  expect(spec(view, 'model').selected).toEqual(['claude']);
  expect(view.result.current.active).toBe(true);
  view.rerender({ rows });
  expect(view.result.current.visible.map(row => row.id)).toEqual(['a', 'c']);
  act(() => spec(view, 'model').onChange([]));
  view.rerender({ rows: [...rows] });
  expect(view.result.current.visible).toEqual(rows);
});
