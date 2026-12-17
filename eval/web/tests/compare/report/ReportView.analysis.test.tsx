// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from '@testing-library/react';
import { render } from 'tests/helpers/testRender';
import { afterEach, expect, it, vi } from 'vitest';
import { ReportView } from '@/compare/report/ReportView';
import { parseCompareUrl } from '@/compare/compareUrl';
import { failAll, legendOf } from 'tests/helpers/testChart';
import { reportFixture } from 'tests/helpers/testReports';

afterEach(cleanup);

function show(data = reportFixture('analysis')) {
  const state = parseCompareUrl(`?runs=${data.meta.run_ids.join(',')}&view=compare&tab=more-analysis`);
  render(<ReportView report={data} legend={legendOf(data)} state={state} navigate={vi.fn()} />);
}

it('opens one count error scatter, explains reliability and shows interview errors without a disclosure', () => {
  show();
  expect(screen.getAllByRole('heading', { level: 3 }).map(h => h.textContent)).toEqual([
    'Count error', 'Reliability', 'Count error by interview',
  ]);
  const caption = screen.getByText(/Same MITI level measures how often/).textContent;
  expect(caption).toContain('Technical, Relational, %CR and R:Q');
  expect(caption).toContain('Repeat agreement measures');
  expect(screen.getByRole('table', { name: 'Count error by interview' }).querySelector('a')?.href).toContain('tab=lines');
  const reliability = screen.getByRole('table', { name: 'Ranked combos' });
  expect(reliability.textContent).toContain('★ best');
  expect(reliability.textContent).not.toMatch(/n=|paired|needs at least two/);
  expect(screen.queryByRole('button', { name: 'Show data' })).toBeNull();
});

it('switches between turns, words and cost within the same count error scatter', () => {
  const data = reportFixture('analysis');
  show(data);
  const group = screen.getByRole('group', { name: 'Count error horizontal axis' });
  const pointXs = () => [...document.querySelectorAll('[data-scatter-point]')].map(point => Number(point.getAttribute('data-x')));
  const turns = pointXs();
  expect(turns.length).toBeGreaterThan(0);
  expect(screen.getByRole('img', { name: 'Count error by turns in coded span' })).toBeTruthy();
  expect(screen.getByText(/one run’s count error for one interview/)).toBeTruthy();
  fireEvent.click(within(group).getByRole('button', { name: 'Words' }));
  expect(screen.getByRole('img', { name: 'Count error by words in coded span' })).toBeTruthy();
  expect(pointXs()).not.toEqual(turns);
  fireEvent.click(within(group).getByRole('button', { name: 'Cost' }));
  expect(screen.getByRole('img', { name: 'Average count error by estimated cost per run' })).toBeTruthy();
  expect(screen.getByText(/average count error across paired interviews/)).toBeTruthy();
  expect(pointXs()).toHaveLength(data.meta.run_ids.length);
});

it('connects each run\'s dots with a line on the turns and words axes only', () => {
  show();
  const group = screen.getByRole('group', { name: 'Count error horizontal axis' });
  const dotsPerRun = () => {
    const counts = new Map<string, number>();
    for (const dot of document.querySelectorAll('[data-scatter-point]')) counts.set(dot.getAttribute('data-combo')!, (counts.get(dot.getAttribute('data-combo')!) ?? 0) + 1);
    return counts;
  };
  const lines = () => [...document.querySelectorAll('[data-scatter-line]')];
  const counts = dotsPerRun();
  expect(counts.size).toBeGreaterThan(0);
  expect(lines().map(line => line.getAttribute('data-scatter-line')).sort()).toEqual([...counts.keys()].sort());
  for (const line of lines()) {
    expect(line.getAttribute('d')!.match(/L/g)).toHaveLength(counts.get(line.getAttribute('data-scatter-line')!)! - 1);
  }
  fireEvent.click(within(group).getByRole('button', { name: 'Words' }));
  expect(lines().length).toBeGreaterThan(0);
  fireEvent.click(within(group).getByRole('button', { name: 'Cost' }));
  expect(lines()).toHaveLength(0);
});

it('keeps a failed run out of best markers and the scatter', () => {
  const data = reportFixture('analysis');
  const bad = data.meta.combos[0].combo_key;
  failAll(data, bad);
  show(data);
  const table = screen.getByRole('table', { name: 'Ranked combos' });
  expect(table.querySelector('.ui-row-danger')?.textContent).not.toContain('★ best');
  fireEvent.click(screen.getByRole('button', { name: 'Cost' }));
  expect(document.querySelector(`[data-combo="${bad}"]`)).toBeNull();
});
