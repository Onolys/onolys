// @vitest-environment jsdom
import { cleanup, fireEvent, screen } from '@testing-library/react';
import { render } from 'tests/helpers/testRender';
import { afterEach, expect, it, vi } from 'vitest';
import { createEvalApi } from '@/api';
import type { ReportMeta } from '@/compare/report/types';
import { ComparisonHeader } from '@/compare/ComparisonHeader';
import { reportFixture } from 'tests/helpers/testReports';
afterEach(cleanup);
const base = reportFixture('overview').meta;
const show = (data: ReportMeta, extra: Record<string, unknown> = {}) => render(<ComparisonHeader api={createEvalApi('', vi.fn())} data={data} runId="r1" task="coding" {...extra}/>);
it('titles the page exactly "Compare - <name>" with a Back to run link and no jumbled text', () => {
 show(base);
 expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('Compare - Synthetic lines');
 expect(screen.getByRole('link', { name: 'Back to run' }).getAttribute('href')).toBe('/?run=r1');
 expect(screen.queryByText(/^Human labels:/)).toBeNull();
 expect(screen.queryByText(/^gi: paired/)).toBeNull();
 expect(screen.queryByText(/^Coverage:/)).toBeNull();
});
it('falls back to the run id when the run has no name', () => {
 show({ ...base, header: { ...base.header, name: null } });
 expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('Compare - r1');
});
it('shows a plain task line and follows the original History or Run entry point', () => {
 const { container } = show(base, { origin: 'history' });
 expect(screen.getByText('Task: MITI coding')).toBeTruthy();
 expect(screen.getByRole('link', { name: 'Back to history' }).getAttribute('href')).toBe('/?view=history');
 expect(container.querySelector('.ui-stat')).toBeNull();
 cleanup();
 show(base, { origin: 'run', originRun: 'original' });
 expect(screen.getByRole('link', { name: 'Back to run' }).getAttribute('href')).toBe('/?run=original');
});
it('keeps the partial badge with the saved counts', () => {
 const partial = { ...base, header: { ...base.header, progress: { done_units: 11, total_units: 15 } }, coverage: { ...base.coverage, eval_status: 'partial' } } as ReportMeta;
 const { container } = show(partial);
 expect(container.querySelector('[data-partial-badge]')!.textContent).toContain('Partial — 11 of 15 runs done');
});
it('Config opens the saved-configuration popup only when the run detail is loaded', () => {
 show(base);
 expect(screen.queryByRole('button', { name: 'Config' })).toBeNull();
 cleanup();
 const run = { run_id: 'r1', name: 'Synthetic lines', engine: 'miti', combo: { model: 'claude', tier: 'synthetic-large', effort: 'low' }, input: { dataset_id: 'synthetic', session_ids: ['s1'] }, repeats: 2 };
 show(base, { run });
 fireEvent.click(screen.getByRole('button', { name: 'Config' }));
 expect(screen.getByRole('dialog')).toBeTruthy();
 expect(screen.getByText('Run configuration')).toBeTruthy();
});
it('styles Back to run as an arrow back link and has no coverage prop', () => {
 show(base);
 const link = screen.getByRole('link', { name: 'Back to run' });
 expect(link.className).toContain('compare-back');
 expect(link.textContent).toContain('←');
});

it('hides engine changes when selected runs share a version', () => {
 show({ ...base, combos: base.combos.map(combo => ({ ...combo, engine_version: 3 })) });
 expect(screen.queryByText(/Engine differs/)).toBeNull();
 expect(screen.queryByRole('button', { name: 'Show changes' })).toBeNull();
});
