// @vitest-environment jsdom
import { cleanup, fireEvent, screen } from '@testing-library/react';
import { render } from 'tests/helpers/testRender';
import { afterEach, expect, it, vi } from 'vitest';
import { reportFixture } from 'tests/helpers/testReports';
import { legendOf } from 'tests/helpers/testChart';
import { ReportView } from '@/compare/report/ReportView';

afterEach(cleanup);
const view = (report = reportFixture('overview')) => render(<ReportView report={report} legend={legendOf(report)} state={{ view: 'compare', runs: report.meta.run_ids }} navigate={vi.fn()} />);

it('honors sections configured to open on demand', () => {
  const report = reportFixture('overview');
  report.sections[0].collapsed = true;
  view(report);
  const toggle = screen.getByRole('button', { name: 'Show leaderboard' });
  expect(toggle.getAttribute('aria-expanded')).toBe('false');
  fireEvent.click(toggle);
  expect(screen.getByRole('heading', { level: 3, name: 'Leaderboard' })).toBeTruthy();
});

it('renders a section caption, cohort coverage and supporting notes', () => {
  const report = reportFixture('overview');
  Object.assign(report.sections[0], { cohort: { paired: 1, of: 2 }, notes: ['Started resets on re-claim.'] });
  view(report);
  expect(screen.getByText('Paired 1 of 2 sessions')).toBeTruthy();
  expect(screen.getByText('Started resets on re-claim.').className).toContain('text-muted-foreground');
});

it('reports an unknown chart id without a chart', () => {
  const report = reportFixture('overview');
  report.sections = [{ ...report.sections[0], id: 'x', chart: { use: 'no.such', with: {} } }];
  view(report);
  expect(screen.getByRole('alert').textContent).toBe('Unknown chart no.such');
});
