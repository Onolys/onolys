// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from '@testing-library/react';
import { render } from 'tests/helpers/testRender';
import { afterEach, expect, it, vi } from 'vitest';
import { ReportView } from '@/compare/report/ReportView';
import { parseCompareUrl } from '@/compare/compareUrl';
import { failAll, legendOf } from 'tests/helpers/testChart';
import { reportFixture } from 'tests/helpers/testReports';

afterEach(cleanup);

const CANONICAL = ['gi', 'question', 'sr', 'cr', 'confront', 'affirm', 'none', 'multi'];

function show(data = reportFixture('overview'), codes = CANONICAL.map(id => ({ id, label: id, definition: id }))) {
  const navigate = vi.fn();
  const state = parseCompareUrl(`?runs=${data.meta.run_ids.join(',')}&view=compare`);
  render(<ReportView report={data} legend={legendOf(data)} state={state} navigate={navigate} codes={codes} />);
  return navigate;
}

it('opens the leaderboard, agreement and confusion without repeated data or legends', () => {
  show();
  expect(screen.getAllByRole('heading', { level: 3 }).map(h => h.textContent)).toEqual([
    'Leaderboard', 'Line-level agreement', 'Confusion matrix',
  ]);
  const table = screen.getByRole('table', { name: 'Ranked combos' });
  for (const name of ['Count error', 'Globals exact match', 'Line match accuracy', 'Line match macro F1', 'Fails', 'Cost', 'Time']) {
    expect(within(table).getByRole('columnheader', { name })).toBeTruthy();
  }
  expect(within(table).queryByRole('columnheader', { name: /slot/i })).toBeNull();
  expect(screen.queryByRole('button', { name: 'Show data' })).toBeNull();
  expect(document.querySelector('.ui-chart-legend')).toBeNull();
  expect(table.textContent).toContain('★ best');
  expect(table.textContent).not.toMatch(/paired|n=|no line-level output/);
});

it('keeps unscored runs muted and out of best markers', () => {
  const data = reportFixture('overview');
  failAll(data, data.meta.combos[0].combo_key);
  show(data);
  const failed = screen.getByRole('table', { name: 'Ranked combos' }).querySelector('.ui-row-danger');
  expect(failed?.textContent).toContain('n/a');
  expect(failed?.textContent).not.toContain('★ best');
});

it('switches agreement to recall and precision, with the run letter as the column heading', () => {
  show();
  const table = screen.getByRole('table', { name: 'Line-level agreement' });
  const firstBar = table.querySelector('[data-bar]') as HTMLElement;
  expect(firstBar).toBeTruthy();
  expect(within(table).getByRole('columnheader', { name: 'A' })).toBeTruthy();
  expect(within(table).getByRole('columnheader', { name: 'B' })).toBeTruthy();
  const group = screen.getByRole('group', { name: 'Agreement metric' });
  const before = table.textContent;
  fireEvent.click(within(group).getByRole('button', { name: 'R' }));
  expect(table.textContent).not.toBe(before);
  expect(within(group).getByRole('button', { name: 'R' }).getAttribute('aria-pressed')).toBe('true');
  fireEvent.click(within(group).getByRole('button', { name: 'P' }));
  expect(within(group).getByRole('button', { name: 'F1' }).getAttribute('aria-pressed')).toBe('false');
  expect(table.textContent).not.toMatch(/P \d|R \d/);
});

it('opens the matching lines for default, reversed and same-run confusion pairs', () => {
  const data = reportFixture('overview');
  const [a, b] = data.meta.run_ids;
  const navigate = show(data);
  const rows = screen.getByRole('combobox', { name: 'Rows' });
  const columns = screen.getByRole('combobox', { name: 'Columns' });
  expect(within(rows).getAllByRole('option').map(option => option.textContent)).toEqual(['Human', 'A', 'B']);
  expect((rows as HTMLSelectElement).value).toBe('human');
  expect((columns as HTMLSelectElement).value).toBe(a);
  const clickCell = () => fireEvent.click(within(screen.getByRole('table', { name: 'Confusion grid' }))
    .getAllByRole('button').find(button => !button.hasAttribute('disabled'))!);
  clickCell();
  expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({
    tab: 'lines', session: 'all', rowLane: undefined, columnLane: undefined,
    code: expect.any(String), metric: expect.any(String), only: undefined,
  }));
  fireEvent.change(rows, { target: { value: b } });
  clickCell();
  expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({ rowLane: b, columnLane: a }));
  fireEvent.change(columns, { target: { value: b } });
  clickCell();
  const jump = navigate.mock.lastCall?.[0];
  expect(jump).toMatchObject({ rowLane: b, columnLane: b });
  expect(jump.code).toBe(jump.metric);
  expect(screen.queryByText('Show lines')).toBeNull();
});

it('offers only line-output runs and defaults to the first of them', () => {
  const data = reportFixture('overview');
  const [unavailable, available] = data.meta.run_ids;
  const section = data.sections.find(item => item.id === 'confusion')!;
  section.rows = section.rows.filter(row => row.combo !== unavailable && row.item !== unavailable);
  show(data);
  const columns = screen.getByRole('combobox', { name: 'Columns' });
  expect((columns as HTMLSelectElement).value).toBe(available);
  expect(within(columns).getAllByRole('option').map(option => option.textContent)).toEqual(['Human', 'B']);
});

it('opens multi-code cells without highlighting them as exact matches', () => {
  const navigate = show();
  const grid = within(screen.getByRole('table', { name: 'Confusion grid' }));
  const exact = grid.getByRole('button', { name: /Rows Human question, columns A question/ });
  const multi = grid.getByRole('button', { name: /Rows Human multi, columns A multi/ });
  expect(exact.closest('td')?.classList.contains('chart-confusion-match')).toBe(true);
  expect(multi.closest('td')?.classList.contains('chart-confusion-match')).toBe(false);
  fireEvent.click(multi);
  expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({ code: 'multi', metric: 'multi' }));
});

it('shows the same fixed code order on both axes, whatever order the matrix arrives in', () => {
  const shuffled = (keys: string[]) => Object.fromEntries(keys.map(code => [code, { question: 1, gi: 1, multi: 1, sr: 1 }]));
  const orders = [['sr', 'multi', 'gi', 'question'], ['multi', 'question', 'sr', 'gi'], ['gi', 'sr', 'question', 'multi']];
  const headers = orders.map(order => {
    const data = reportFixture('overview');
    const row = data.sections.find(item => item.id === 'confusion')!.rows.find(item => item.combo === 'human' && item.item === data.meta.run_ids[0])!;
    row.extra = { matrix: shuffled(order) };
    show(data);
    const grid = screen.getByRole('table', { name: 'Confusion grid' });
    const columns = within(grid).getAllByRole('columnheader').slice(1).map(cell => cell.textContent);
    const rowNames = within(grid).getAllByRole('rowheader').map(cell => cell.textContent);
    cleanup();
    expect(rowNames).toEqual(columns);
    return columns;
  });
  for (const columns of headers) expect(columns).toEqual(['gi', 'question', 'sr', 'multi']);
});

it('puts a code missing from the report list after the listed ones, alphabetically', () => {
  const data = reportFixture('overview');
  const row = data.sections.find(item => item.id === 'confusion')!.rows.find(item => item.combo === 'human' && item.item === data.meta.run_ids[0])!;
  row.extra = { matrix: { zeta: { sr: 1, alpha: 1 } } };
  show(data);
  const grid = screen.getByRole('table', { name: 'Confusion grid' });
  expect(within(grid).getAllByRole('columnheader').slice(1).map(cell => cell.textContent)).toEqual(['sr', 'alpha', 'zeta']);
});

it('opens a model-row, human-column cell as the human code and the model code', () => {
  const data = reportFixture('overview');
  const [a] = data.meta.run_ids;
  const navigate = show(data);
  fireEvent.change(screen.getByRole('combobox', { name: 'Rows' }), { target: { value: a } });
  fireEvent.change(screen.getByRole('combobox', { name: 'Columns' }), { target: { value: 'human' } });
  fireEvent.click(within(screen.getByRole('table', { name: 'Confusion grid' })).getByRole('button', { name: /Rows A cr, columns Human multi/ }));
  expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({
    tab: 'lines', session: 'all', rowLane: undefined, columnLane: undefined, code: 'multi', metric: 'cr',
  }));
});
