// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from '@testing-library/react';
import { render } from 'tests/helpers/testRender';
import { afterEach, expect, it, vi } from 'vitest';
import { ReportView } from '@/compare/report/ReportView';
import { parseCompareUrl } from '@/compare/compareUrl';
import { failAll, legendOf } from 'tests/helpers/testChart';
import { reportFixture } from 'tests/helpers/testReports';

afterEach(cleanup);

function show(data = reportFixture('overview')) {
  const navigate = vi.fn();
  const state = parseCompareUrl(`?runs=${data.meta.run_ids.join(',')}&view=compare`);
  render(<ReportView report={data} legend={legendOf(data)} state={state} navigate={navigate} />);
  return navigate;
}

it('opens the leaderboard, agreement and confusion without repeated data or legends', () => {
  show();
  expect(screen.getAllByRole('heading', { level: 3 }).map(h => h.textContent)).toEqual([
    'Leaderboard', 'Line-level agreement', 'Confusion',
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
    tab: 'lines', session: 'all', rowLane: 'human', columnLane: a,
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
