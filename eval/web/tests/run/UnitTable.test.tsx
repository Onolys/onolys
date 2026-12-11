// @vitest-environment jsdom
import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { render } from 'tests/helpers/testRender';
import { afterEach, expect, it, vi } from 'vitest';
import { createEvalApi, type RunDetail, type RunUnit } from '@/api';
import { UnitTable } from '@/run/UnitTable';

afterEach(cleanup);
const base: Omit<RunDetail, 'units'> = { can_manage: true, error_code: null, run_id: 'r1', status: 'partial', created_at: '2026-11-23T10:00:00Z', input: { dataset_id: 'd', session_ids: ['s1'] }, launch_id: 'launch', task: 'coding', engine: 'miti', combo: { model: 'claude', tier: 'sonnet', effort: 'low' }, combo_key: 'claude/sonnet/low', session_count: 1, session_set_hash: 'hash', repeats: 3, total_units: 4, completed_units: 4, done_units: 2, failed_units: 1, cancelled_units: 0, usage: { input_tokens: 0, output_tokens: 0 }, cost_usd_est: null, unpriced_units: 0, engine_version: 5, engine_git_sha: 'test-sha', eval_git_sha: 'eval-sha' };
const combo = (model: string, tier: string, effort: string) => ({ model, tier, effort });
const units: RunUnit[] = [
  { unit_id: 'u-b', session_id: 's2', engine: 'miti', combo: combo('claude', 'sonnet', 'high'), combo_key: 'claude/sonnet/high', error_code: null, repeat: 1, status: 'done', stage: 'saved' },
  { unit_id: 'u-a', session_id: 's1', engine: 'miti', combo: combo('gemini', 'pro', 'low'), combo_key: 'gemini/pro/low', repeat: 0, status: 'failed', stage: 'coding', error_code: 'invalid_parameters' },
  { unit_id: 'u-single', session_id: 's3', engine: 'miti', combo: base.combo, combo_key: base.combo_key, repeat: 0, status: 'done', error_code: null },
  { unit_id: 'u-c', session_id: 's4', engine: 'miti', combo: combo('claude', 'opus', 'mid'), combo_key: 'claude/opus/mid', error_code: null, repeat: 2, status: 'running', stage: 'coding' },
];
const run = (): RunDetail => ({ ...base, units });
const show = (r = run(), api = createEvalApi('', vi.fn())) => render(<UnitTable api={api} runId="r1" run={r} />);
const sessions = () => screen.getAllByRole('row').slice(1).map(row => within(row).getAllByRole('cell')[0].textContent);

it('headers are plain headers (no buttons) and every column is sortable both ways', () => {
  show();
  const heads = screen.getAllByRole('columnheader');
  expect(heads.map(h => h.textContent)).toEqual(['Session', 'Engine', 'Model', 'Tier', 'Effort', 'Attempt', 'Status', 'Stage', 'Result']);
  for (const h of heads) { expect(h.querySelector('button')).toBeNull(); expect(h.getAttribute('aria-sort')).toBe('none'); }
  for (const [i, h] of heads.entries()) {
    fireEvent.click(h); expect(h.getAttribute('aria-sort')).toBe('ascending');
    const asc = screen.getAllByRole('row').slice(1).map(r => within(r).getAllByRole('cell')[i].textContent);
    fireEvent.click(h); expect(h.getAttribute('aria-sort')).toBe('descending');
    const desc = screen.getAllByRole('row').slice(1).map(r => within(r).getAllByRole('cell')[i].textContent);
    expect(desc.length).toBe(4); expect(asc.length).toBe(4);
    fireEvent.click(h);
  }
  fireEvent.click(heads[0]); expect(sessions()).toEqual(['s1', 's2', 's3', 's4']);
  fireEvent.click(heads[0]); expect(sessions()).toEqual(['s4', 's3', 's2', 's1']);
});
const rowOf = (session: string) => screen.getAllByRole('row').find(r => r.textContent?.includes(session))!;
const openFilters = () => fireEvent.click(screen.getByRole('button', { name: 'Filters' }));
const pick = (filter: string, option: string) => {
  fireEvent.keyDown(within(screen.getByRole('group', { name: 'Filters' })).getByRole('button', { name: new RegExp(`^${filter}`) }), { key: 'Enter' });
  fireEvent.click(screen.getByRole('menuitemcheckbox', { name: option }));
  fireEvent.keyDown(screen.getByRole('menu'), { key: 'Escape' });
};

it('uses the shared search bar with the filters closed by default and no native selects', () => {
  show();
  expect(screen.getByRole('searchbox', { name: 'Search units' })).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Search' })).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Filters' }).getAttribute('aria-expanded')).toBe('false');
  expect(screen.queryByRole('group', { name: 'Filters' })).toBeNull();
  expect(document.querySelector('select')).toBeNull();
  expect(screen.getByRole('table', { name: 'Unit progress' }).className).toContain('ui-resizable-table');
  expect(screen.getAllByRole('separator')).toHaveLength(9);
});
it('searches on Enter and on the search button, not while typing', () => {
  show();
  const box = screen.getByRole('searchbox', { name: 'Search units' });
  fireEvent.change(box, { target: { value: 'gemini' } });
  expect(sessions()).toEqual(['s2', 's1', 's3', 's4']);
  fireEvent.keyDown(box, { key: 'Enter' });
  expect(sessions()).toEqual(['s1']);
  fireEvent.change(box, { target: { value: 'opus' } });
  fireEvent.click(screen.getByRole('button', { name: 'Search' }));
  expect(sessions()).toEqual(['s4']);
});
it('filter button toggles Status, Engine, Model, Tier, Effort and Session filters', () => {
  show();
  openFilters();
  const group = screen.getByRole('group', { name: 'Filters' });
  expect(within(group).getAllByRole('button').map(b => b.textContent)).toEqual(['Status', 'Engine', 'Model', 'Tier', 'Effort', 'Session']);
  openFilters();
  expect(screen.queryByRole('group', { name: 'Filters' })).toBeNull();
});
it('filters are multi-select and combine across filters', () => {
  show(); openFilters();
  pick('Status', 'done');
  expect(sessions()).toEqual(['s2', 's3']);
  pick('Status', 'failed');
  expect(sessions()).toEqual(['s2', 's1', 's3']);
  expect(within(screen.getByRole('group', { name: 'Filters' })).getByRole('button', { name: /^Status/ }).textContent).toBe('Status 2');
  pick('Model', 'claude');
  expect(sessions()).toEqual(['s2', 's3']);
  pick('Session', 's3');
  expect(sessions()).toEqual(['s3']);
  pick('Tier', 'opus');
  expect(screen.getByText('No units match.')).toBeTruthy();
  expect(screen.queryByText('s3')).toBeNull();
});
it('shows statuses as chips, truncates with a title, and tones failed rows', () => {
  show();
  const failed = rowOf('s1');
  expect(failed.className).toContain('ui-row-danger');
  expect(failed.querySelector('[data-tone="failed"]')).toBeTruthy();
  expect(within(failed).getAllByRole('cell')[2].getAttribute('title')).toBe('gemini');
  expect(screen.getAllByRole('table')[0].textContent).toContain('2 / 3');
});
it('result column shows the error code as a chip (not a button) and has no per-row buttons', () => {
  show();
  const chip = within(rowOf('s1')).getByText('invalid_parameters');
  expect(chip.closest('[data-tone="failed"]')).toBeTruthy();
  expect(chip.closest('button')).toBeNull();
  expect(screen.queryByRole('button', { name: 'View JSON' })).toBeNull();
  expect(screen.queryByRole('button', { name: /error details/i })).toBeNull();
  expect(screen.queryByRole('button', { name: 'Details' })).toBeNull();
});
it.each(['queued', 'running', 'cancelled'] as const)('opens keyboard-accessible details for a %s unit', status => {
  const output = vi.fn();
  const api = { ...createEvalApi('', vi.fn()), output };
  const user = { ...units[3], status, unit_id: status === 'queued' ? 'cell-test' : 'u-c' };
  show({ ...run(), units: [...units.slice(0, 3), user] }, api);
  for (const session of ['s1', 's2', 's3', 's4']) expect(rowOf(session).getAttribute('tabindex')).toBe('0');
  const row = rowOf('s4');
  fireEvent.keyDown(row, { key: 'Enter' });
  const dialog = screen.getByRole('dialog', { name: 'Unit details' });
  for (const text of [status, 'coding', '3 / 3', user.unit_id, 's4']) expect(within(dialog).getByText(text)).toBeTruthy();
  expect(Boolean(within(dialog).queryByRole('link', { name: 'Logs' }))).toBe(status !== 'queued');
  expect(output).not.toHaveBeenCalled();
});
it('keeps the open details and updates status when a queued placeholder gains a worker ID', () => {
  const queued = { ...units[3], unit_id: 'cell-test', status: 'queued' as const };
  const api = createEvalApi('', vi.fn());
  const view = show({ ...run(), units: [queued] }, api);
  fireEvent.click(rowOf('s4'));
  const dialog = screen.getByRole('dialog', { name: 'Unit details' });
  expect(within(dialog).getByText('queued')).toBeTruthy();
  view.rerender(<UnitTable api={api} runId="r1" run={{ ...run(), units: [units[3]] }} />);
  expect(screen.getByRole('dialog', { name: 'Unit details' })).toBe(dialog);
  expect(within(dialog).getByText('running')).toBeTruthy();
  expect(within(dialog).getByRole('link', { name: 'Logs' })).toBeTruthy();
});
it('clicking a failed row opens the error dialog, which works without an error code', () => {
  show({ ...run(), units: units.map(unit => ({ ...unit, error_code: null })) });
  fireEvent.click(rowOf('s1'));
  const dialog = screen.getByRole('dialog', { name: 'Unit u-a failed' });
  expect(within(dialog).getByText('Unknown error')).toBeTruthy();
});
it('clicking a done row opens the unit output popup with the unit id (copyable) and the output', async () => {
  const api = { ...createEvalApi('', vi.fn()), output: vi.fn().mockResolvedValue({ stored: true }) };
  show(run(), api);
  expect(api.output).not.toHaveBeenCalled();
  fireEvent.click(rowOf('s2'));
  await act(async () => {});
  expect(api.output).toHaveBeenCalledWith('r1', 'u-b', expect.any(AbortSignal));
  const dialog = screen.getByRole('dialog', { name: 'Unit output' });
  expect(within(dialog).getByText('u-b')).toBeTruthy();
  expect(within(dialog).getByRole('button', { name: 'Copy unit id' })).toBeTruthy();
  expect(within(dialog).getByText(/"stored": true/)).toBeTruthy();
});
it('Enter on a focused row opens its details', async () => {
  const api = { ...createEvalApi('', vi.fn()), output: vi.fn().mockResolvedValue({ stored: true }) };
  show(run(), api);
  fireEvent.keyDown(rowOf('s3'), { key: 'Enter' });
  await act(async () => {});
  expect(api.output).toHaveBeenCalledWith('r1', 'u-single', expect.any(AbortSignal));
  expect(screen.getByRole('dialog', { name: 'Unit output' })).toBeTruthy();
});
it('inline output opens without fetching, and closing returns focus to the row', async () => {
  const api = { ...createEvalApi('', vi.fn()), output: vi.fn() };
  show({ ...run(), units: units.map(unit => unit.unit_id === 'u-b' ? { ...unit, output: { inline: 1 } } : unit) }, api);
  const row = rowOf('s2'); row.focus(); fireEvent.click(row);
  await act(async () => {});
  expect(api.output).not.toHaveBeenCalled();
  expect(screen.getByText(/"inline": 1/)).toBeTruthy();
  fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Escape' });
  await waitFor(() => expect(document.activeElement).toBe(row));
});
it('has an explainer and a muted footnote, and a fixed-layout table with no scroll wrapper', () => {
  show();
  expect(screen.getByRole('heading', { name: 'Unit progress' })).toBeTruthy();
  expect(document.querySelector('.run-units p.text-muted-foreground')?.textContent).toContain('click a row');
  expect(document.querySelector('.run-units-explainer')?.textContent).toContain('Each unit is one attempt for a session.');
  expect(document.querySelector('.run-units')?.textContent).not.toMatch(/runs done/);
  expect(document.querySelector('.ui-table')).toBeTruthy();
});
it('gives short sortable headers enough width not to truncate (Tier, Effort, Attempt)', () => {
  show();
  const width = (name: string) => parseFloat(screen.getByRole('columnheader', { name }).style.width);
  expect(width('Tier')).toBeGreaterThanOrEqual(7);
  expect(width('Effort')).toBeGreaterThanOrEqual(9);
  expect(width('Attempt')).toBeGreaterThanOrEqual(10);
  const total = screen.getAllByRole('columnheader').reduce((sum, h) => sum + parseFloat(h.style.width), 0);
  expect(total).toBe(100);
});
it('the output popup shows codes and globals formatted, with raw JSON behind a disclosure', async () => {
  const output = { behaviours: [{ item_id: 'RE', instances_total: 4 }], globals: [{ item_id: 'empathy', onolys: { score: 3 } }, { item_id: 'evoc', onolys: { score: null } }] };
  const api = { ...createEvalApi('', vi.fn()), output: vi.fn().mockResolvedValue(output) };
  show(run(), api);
  fireEvent.click(rowOf('s2'));
  await act(async () => {});
  const dialog = screen.getByRole('dialog', { name: 'Unit output' });
  expect(within(within(dialog).getByRole('region', { name: 'Codes' })).getByText('RE').nextSibling?.textContent).toBe('4');
  expect(within(within(dialog).getByRole('region', { name: 'Globals' })).getByText('evoc').nextSibling?.textContent).toBe('n/a');
  expect(within(dialog).queryByText(/"instances_total"/)).toBeNull();
  fireEvent.click(within(dialog).getByRole('button', { name: 'Raw JSON' }));
  expect(within(dialog).getByText(/"instances_total": 4/)).toBeTruthy();
});
