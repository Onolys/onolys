// @vitest-environment jsdom
import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { currentLocation, render } from 'tests/helpers/testRender';
import { optionsFixture } from 'tests/helpers/testOptions';
import type { ComponentProps } from 'react';
import { afterEach, expect, it, vi } from 'vitest';
import { History } from '@/history/History';
import { RunView } from '@/run/RunView';
import { createEvalApi, type EvalApi, type RunDetail, type RunSummary } from '@/api';
afterEach(() => { cleanup(); vi.useRealTimers(); });
const combo = { model: 'claude', tier: 'sonnet', effort: 'low' };
const unitMetadata = { combo, combo_key: 'claude/sonnet/low', repeat: 0, error_code: null };
const summary = (): RunSummary => ({ can_manage: true, error_code: null, run_id: 'r1', status: 'done', created_at: '2026-11-23T10:00:00Z', input: { dataset_id: 'saved', session_ids: ['s1'] }, launch_id: 'launch', task: 'coding', engine: 'miti', combo, combo_key: 'claude/sonnet/low', session_count: 1, session_set_hash: 'hash', repeats: 3, total_units: 4, completed_units: 4, done_units: 3, failed_units: 1, cancelled_units: 0, usage: { input_tokens: 10, output_tokens: 4 }, cost_usd_est: .012, unpriced_units: 1, engine_version: 5, engine_git_sha: 'abc123', eval_git_sha: 'eval-sha' });
const detail = (status: RunDetail['status'] = 'done'): RunDetail => ({ ...summary(), status, units: [{ ...unitMetadata, unit_id: 'u1', session_id: 's1', engine: 'miti', repeat: 0, status: 'done', stage: 'saved' }, { ...unitMetadata, unit_id: 'u3', session_id: 's1', engine: 'miti', repeat: 2, status: 'failed', error_code: 'internal_error' }] });

function renderRunView({
  saved = detail(),
  runId = saved.run_id,
  ...endpoints
}: { saved?: RunDetail } & Partial<Pick<ComponentProps<typeof RunView>, 'runId'>> & Partial<EvalApi> = {}) {
  const api = { ...createEvalApi('', vi.fn()), run: vi.fn().mockResolvedValue(saved), ...endpoints };
  return render(<RunView api={api} runId={runId} />);
}

/** The done unit's row (stage "saved") is the click target that opens its output. */
const unitRow = () => screen.getByText('saved').closest('tr')!;
it('provenance shows identities and the saved combo', async () => {
 renderRunView();
 await act(async () => {});
 fireEvent.click(screen.getByRole('button', { name: 'Config' }));
 fireEvent.click(screen.getByRole('button', { name: 'Show raw JSON' }));
 expect(screen.getByText(/"eval_git_sha": "eval-sha"/)).toBeTruthy();
 expect(screen.getByText(/"combo_key": "claude\/sonnet\/low"/)).toBeTruthy();
});
it('does not render the removed embedded comparison or summary', async () => {
 renderRunView();
 await screen.findByRole('heading', {name:'Run - r1'}); expect(screen.queryByRole('tab', {name:'Summary'})).toBeNull(); expect(screen.queryByRole('heading', {name:'Compare'})).toBeNull();
});
it('polls at 3s, stops terminal, loads JSON lazily as escaped text and aborts unmount', async () => {
  vi.useFakeTimers();
  const run = vi.fn().mockResolvedValueOnce(detail('running')).mockResolvedValue(detail());
  const output = vi.fn().mockResolvedValue({ text: '<img src=x onerror=alert(1)>' });
  const view = renderRunView({ run, output });
  await act(async () => {});
  expect(run).toHaveBeenCalledTimes(1);
  await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
  expect(run).toHaveBeenCalledTimes(2);
  await act(async () => { await vi.advanceTimersByTimeAsync(9000); });
  expect(run).toHaveBeenCalledTimes(2);
  expect(output).not.toHaveBeenCalled();
  fireEvent.click(unitRow());
  await act(async () => {});
  expect(output).toHaveBeenCalledWith('r1', 'u1', expect.any(AbortSignal));
  expect(screen.getByText(/<img src=x/)).toBeTruthy();
  expect(document.querySelector('img')).toBeNull();
  view.unmount();
});
it('aborts an in-flight run status request on unmount', async () => {
  const run = vi.fn((_id: string, _signal?: AbortSignal) => new Promise<never>(() => {}));
  const view = renderRunView({ run });
  await act(async () => {});
  const signal = run.mock.calls[0][1] as AbortSignal;
  expect(signal.aborted).toBe(false);
  view.unmount();
  expect(signal.aborted).toBe(true);
});
it('loads spilled JSON lazily from the detail wire shape with output and private ref omitted', async () => {
  const saved = detail();
  expect(saved.units[0]).not.toHaveProperty('output');
  expect(saved.units[0]).not.toHaveProperty('output_ref');
  const output = vi.fn().mockResolvedValue({ stored: true });
  renderRunView({ saved, output });
  await act(async () => {});
  expect(output).not.toHaveBeenCalled();
  fireEvent.click(unitRow());
  await act(async () => {});
  expect(output).toHaveBeenCalledExactlyOnceWith('r1', 'u1', expect.any(AbortSignal));
  expect(screen.getByText(/"stored": true/)).toBeTruthy();
});
it.each([null, false, 0, ''])('renders inline JSON %j without fetching', async inlineOutput => {
  const saved = detail();
  saved.units[0] = { ...saved.units[0], output: inlineOutput };
  const output = vi.fn();
  renderRunView({ saved, output });
  await act(async () => {});
  fireEvent.click(unitRow());
  await act(async () => {});
  expect(output).not.toHaveBeenCalled();
  expect(within(screen.getByRole('dialog', { name: 'Unit output' })).getByTestId('json-scroll').textContent).toBe(JSON.stringify(inlineOutput, null, 2));
});
it('refreshes terminal cancellation details before stopping polling', async () => {
  vi.useFakeTimers();
  const cancelled = { ...detail('cancelled'), done_units: 0, completed_units: 4, cancelled_units: 2, units: [{ ...detail().units[0], unit_id: 'cancelled-unit', status: 'cancelled' as const }] };
  const run = vi.fn().mockResolvedValueOnce(detail('running')).mockResolvedValue(cancelled);
  const cancel = vi.fn().mockResolvedValue({ run_id: 'r1', status: 'cancelled' });
  renderRunView({ run, cancel });
  await act(async () => {});
  fireEvent.click(screen.getByRole('button', { name: 'Cancel run' }));
  fireEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Cancel run' }));
  await act(async () => {});
  expect(cancel).toHaveBeenCalledWith('r1');
  expect(run).toHaveBeenCalledTimes(2);
  expect(screen.getByRole('status', { name: 'Run status' }).textContent).toBe('Cancelled0 of 4 done1 failed2 cancelled');
  expect(unitRow().getAttribute('tabindex')).toBeNull();
  await act(async () => { await vi.advanceTimersByTimeAsync(6000); });
  expect(run).toHaveBeenCalledTimes(2);
});
it('keeps polling after cancellation while in-flight work runs, then shows final outputs and costs', async () => {
  vi.useFakeTimers();
  const pending = { ...detail('running'), completed_units: 0, units: [{ ...detail().units[0], status: 'running' as const }], cost_usd_est: 0 };
  const done = { ...detail('done'), cost_usd_est: 0.25 };
  const run = vi.fn().mockResolvedValueOnce(pending).mockResolvedValueOnce(pending).mockResolvedValue(done);
  const cancel = vi.fn().mockResolvedValue({ run_id: 'r1', status: 'running' });
  renderRunView({ run, cancel });
  await act(async () => {});
  expect(unitRow().getAttribute('tabindex')).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: 'Cancel run' }));
  fireEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Cancel run' }));
  await act(async () => {});
  expect(run).toHaveBeenCalledTimes(2);
  await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
  expect(run).toHaveBeenCalledTimes(3);
  expect(screen.getByRole('status', { name: 'Run status' }).textContent).toBe('Done3 of 4 done1 failed0 cancelled');
  expect(unitRow().getAttribute('tabindex')).toBe('0');
  expect(screen.getByText(/~\$0.2500/)).toBeTruthy();
  await act(async () => { await vi.advanceTimersByTimeAsync(9000); });
  expect(run).toHaveBeenCalledTimes(3);
});
it.each(['done', 'partial', 'failed', 'cancelled'] as const)('does not poll terminal %s runs', async status => {
  vi.useFakeTimers();
  const run = vi.fn().mockResolvedValue(detail(status));
  renderRunView({ run });
  await act(async () => {});
  await act(async () => { await vi.advanceTimersByTimeAsync(9000); });
  expect(run).toHaveBeenCalledTimes(1);
  expect(screen.queryByRole('button', { name: 'Cancel run' })).toBeNull();
});
it('aborts in-flight progress requests on unmount and never schedules another poll', async () => {
  vi.useFakeTimers();
  let resolve!: (value: RunDetail) => void;
  const run = vi.fn().mockImplementation(() => new Promise<RunDetail>(finish => { resolve = finish; }));
  const view = renderRunView({ run });
  const signal = run.mock.calls[0][1] as AbortSignal;
  view.unmount();
  expect(signal.aborted).toBe(true);
  await act(async () => { resolve(detail('running')); await vi.advanceTimersByTimeAsync(9000); });
  expect(run).toHaveBeenCalledTimes(1);
});

it('keeps polling with backoff after a failed status poll and shows a non-blocking error', async () => {
  vi.useFakeTimers();
  const run = vi.fn().mockRejectedValueOnce(new Error('net down')).mockRejectedValueOnce(new Error('net down')).mockResolvedValueOnce(detail('running')).mockResolvedValue(detail());
  renderRunView({ run });
  await act(async () => {});
  expect(run).toHaveBeenCalledTimes(1);
  expect(screen.getByText(/net down/)).toBeTruthy();
  await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
  expect(run).toHaveBeenCalledTimes(2);
  await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
  expect(run).toHaveBeenCalledTimes(2);
  await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
  expect(run).toHaveBeenCalledTimes(3);
  expect(screen.queryByText(/net down/)).toBeNull();
  expect(screen.getByRole('button', { name: 'Cancel run' })).toBeTruthy();
  await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
  expect(run).toHaveBeenCalledTimes(4);
  expect(screen.queryByRole('button', { name: 'Cancel run' })).toBeNull();
});
it('shows the cancelling note and hides Cancel when the run summary says cancel_requested', async () => {
  vi.useFakeTimers();
  renderRunView({ saved: { ...detail('running'), cancel_requested: true } });
  await act(async () => {});
  expect(screen.queryByRole('button', { name: 'Cancel run' })).toBeNull();
  expect(screen.getByText('Cancelled — runs already in progress will finish; no new runs start.')).toBeTruthy();
  expect(screen.getByText('Cancelling')).toBeTruthy();
});
it('history loads more using the server cursor, retains rows on failure and retries that page', async () => {
  const runs = vi.fn().mockResolvedValueOnce({ runs: [summary()], next_cursor: 'page2' }).mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce({ runs: [{ ...summary(), run_id: 'r2' }], next_cursor: null });
  renderHistory({ runs });
  await screen.findByText('saved');
  fireEvent.click(screen.getByRole('button', { name: 'Load more' })); await screen.findByText('offline');
  expect(screen.getAllByText('saved')).toHaveLength(1);
  fireEvent.click(screen.getByRole('button', { name: 'Retry history' })); await act(async () => {});
  expect(screen.getAllByText('saved')).toHaveLength(2); expect(screen.getByText('2 runs')).toBeTruthy();
  expect(runs.mock.calls[1][1]).toBe('page2'); expect(runs.mock.calls[2][1]).toBe('page2');
  expect(screen.queryByRole('button', { name: 'Load more' })).toBeNull();
});
it('stops polling a structured HTTP 404 until an explicit retry', async () => {
  vi.useFakeTimers(); const fetcher = vi.fn<typeof fetch>().mockResolvedValue(new Response('{"error":{"code":"not_found","message":"Resource not found."}}', { status: 404 }));
  renderRunView({ ...createEvalApi('', fetcher), runId: 'missing' }); await act(async () => {});
  await act(async () => { await vi.advanceTimersByTimeAsync(90000); }); expect(fetcher).toHaveBeenCalledTimes(1);
  expect(screen.getByRole('alert').textContent).not.toContain('Still trying');
  fireEvent.click(screen.getByRole('button', { name: 'Retry run status' })); await act(async () => {}); expect(fetcher).toHaveBeenCalledTimes(2);
});
it('aborts stale history requests on API change and ignores late results', async () => {
  let resolve!: (value: { runs: RunSummary[]; next_cursor: null }) => void;
  const old = { ...historyApi(), runs: vi.fn().mockImplementation(() => new Promise(r => { resolve = r; })) };
  const view = render(<History api={old} onOpen={vi.fn()} />);
  const fresh = { ...historyApi(), runs: vi.fn().mockResolvedValue({ runs: [{ ...summary(), run_id: 'fresh' }], next_cursor: null }) };
  view.rerender(<History api={fresh} onOpen={vi.fn()} />); await screen.findByText('saved');
  expect(old.runs.mock.calls[0][0].aborted).toBe(true);
  await act(async () => { resolve({ runs: [summary()], next_cursor: null }); }); expect(screen.getAllByText('saved')).toHaveLength(1);
  fireEvent.click(screen.getByText('saved')); expect(currentLocation()).toBe('/?view=compare&runs=fresh');
});
it('shows the engine version and short SHA with the full SHA as hover text, and clicking it still opens the run', async () => {
 const sha = 'abcdef0123456789abcdef0123456789abcdef01';
 const onOpen = vi.fn();
 render(<History api={{ ...historyApi(), runs: vi.fn().mockResolvedValue({ runs: [{ ...summary(), status: 'running' as const, engine_git_sha: sha }] }) }} onOpen={onOpen} />);
 const version = await screen.findByText('engine-v5');
 const cell = version.closest('td');
 expect(cell?.textContent).toContain('abcdef0');
 expect(cell?.querySelector('button')).toBeNull();
 expect(version.closest('[title]')?.getAttribute('title')).toBe(sha);
 fireEvent.click(version);
 expect(onOpen).toHaveBeenCalledExactlyOnceWith('r1');
});

it('offers the base run status in the Status filter, not the long partial label, and matches on it', async () => {
 const rows = [summary(), { ...summary(), run_id: 'p', name: 'part', status: 'partial' as const, done_units: 1, total_units: 3, failed_units: 2 }];
 renderHistory({ runs: vi.fn().mockResolvedValue({ runs: rows }) });
 await screen.findByRole('checkbox', { name: 'Select part' });
 pickFilter('Status', 'partial');
 expect(screen.getAllByRole('menuitemcheckbox').map(option => option.textContent)).toEqual(['done', 'partial']);
 expect(screen.getByText('1 run')).toBeTruthy(); expect(screen.getByRole('checkbox', { name: 'Select part' })).toBeTruthy(); expect(screen.queryByRole('checkbox', { name: 'Select saved' })).toBeNull();
});

it('history searches the complete saved configuration across cursor pages without fetching details', async () => {
 const remote = { ...summary(), run_id: 'remote', name: 'Evening', description: 'Rare metadata', combo: { model: 'gemini', tier: 'pro', effort: 'high' }, combo_key: 'gemini/pro/high', eval_git_sha: 'different-eval-sha' };
 const api = { ...historyApi(), runs: vi.fn().mockResolvedValueOnce({ runs: [summary()], next_cursor: 'tail' }).mockResolvedValueOnce({ runs: [remote] }), run: vi.fn() };
 render(<History api={api} onOpen={vi.fn()} />);
 await screen.findByText('saved');
 searchFor('RARE METADATA');
 await screen.findByRole('checkbox', { name: 'Select Evening' });
 expect(api.runs.mock.calls[1][1]).toBe('tail'); expect(api.run).not.toHaveBeenCalled();
 expect(screen.getByText('1 run')).toBeTruthy();
 searchFor('different-eval-sha');
 expect(screen.getAllByRole('checkbox')).toHaveLength(1);
 searchFor('');
 expect(screen.getAllByRole('checkbox')).toHaveLength(2);
 expect(screen.getByText('2 runs')).toBeTruthy();
});
it('search runs on Enter and on the search button, not while typing', async () => {
 renderHistory({ runs: vi.fn().mockResolvedValue({ runs: [summary(), { ...summary(), run_id: 'r2', name: 'other', input: { dataset_id: 'second', session_ids: ['s1'] } }] }) });
 await screen.findByText('saved');
 const box = screen.getByRole('searchbox', { name: 'Search history' });
 fireEvent.change(box, { target: { value: 'second' } });
 expect(screen.getByText('2 runs')).toBeTruthy();
 fireEvent.keyDown(box, { key: 'Enter' });
 expect(screen.getByText('1 run')).toBeTruthy();
 fireEvent.change(box, { target: { value: 'saved' } });
 fireEvent.click(screen.getByRole('button', { name: 'Search' }));
 expect(screen.queryByText('second')).toBeNull(); expect(screen.getByText('saved')).toBeTruthy();
 expect(screen.queryByText('Search history')).toBeNull();
});
it('keeps the filters closed until the filter button is clicked and offers Engine, Engine version, Dataset, Eval, Model, Tier, Effort and Status in order', async () => {
 renderHistory({ runs: vi.fn().mockResolvedValue({ runs: [summary()] }) });
 await screen.findByText('saved');
 expect(screen.queryByRole('group', { name: 'Filters' })).toBeNull();
 fireEvent.click(screen.getByRole('button', { name: 'Filters' }));
 const group = screen.getByRole('group', { name: 'Filters' });
 expect(within(group).getAllByRole('button').map(button => button.textContent)).toEqual(['Engine', 'Engine version', 'Dataset', 'Eval', 'Model', 'Tier', 'Effort', 'Status']);
 expect(screen.queryByLabelText('Date from')).toBeNull(); expect(screen.queryByRole('textbox', { name: /Filter/ })).toBeNull();
 fireEvent.click(screen.getByRole('button', { name: 'Filters' }));
 expect(screen.queryByRole('group', { name: 'Filters' })).toBeNull();
});
it('multi-select filters combine options with OR within a filter and AND across filters, from the distinct loaded values', async () => {
 const rows = [summary(), { ...summary(), run_id: 'g', input: { dataset_id: 'gem', session_ids: ['s1'] }, combo: { model: 'gemini', tier: 'pro', effort: 'high' } },
  { ...summary(), run_id: 'o', input: { dataset_id: 'oth', session_ids: ['s1'] }, combo: { model: 'other', tier: 'pro', effort: 'low' }, status: 'failed' as const }];
 renderHistory({ runs: vi.fn().mockResolvedValue({ runs: rows }) });
 await screen.findByText('saved');
 expect(screen.getByText('3 runs')).toBeTruthy();
 pickFilter('Model', 'claude');
 expect(screen.getByText('1 run')).toBeTruthy(); expect(screen.queryByText('gem')).toBeNull();
 expect(screen.getAllByRole('menuitemcheckbox').map(option => option.textContent)).toEqual(['claude', 'gemini', 'other']);
 pickFilter('Model', 'gemini');
 expect(screen.getByText('2 runs')).toBeTruthy(); expect(screen.getByText('gem')).toBeTruthy();
 pickFilter('Tier', 'pro');
 expect(screen.getByText('1 run')).toBeTruthy(); expect(screen.queryByText('saved')).toBeNull();
 expect(screen.getByRole('button', { name: 'Model 2' })).toBeTruthy();
 pickFilter('Model', 'claude');
 pickFilter('Model', 'gemini');
 expect(screen.getByText('2 runs')).toBeTruthy();
});
it('opens the run result page when the whole row is clicked or activated by keyboard, but not from the select checkbox', async () => {
 const onOpen = vi.fn();
 render(<History api={{ ...historyApi(), runs: vi.fn().mockResolvedValue({ runs: [summary(), { ...summary(), run_id: 'r2', name: 'Second', status: 'running' as const }] }) }} onOpen={onOpen} />);
 const row = (await screen.findAllByRole('row'))[1];
 expect(row.className).toContain('cursor-pointer'); expect(row.getAttribute('tabindex')).toBe('0');
 fireEvent.click(within(row).getByText('saved'));
 expect(currentLocation()).toBe('/?view=compare&runs=r1');
 fireEvent.click(within(screen.getAllByRole('row')[2]).getByText('running'));
 expect(onOpen).toHaveBeenCalledExactlyOnceWith('r2');
 onOpen.mockClear();
 fireEvent.keyDown(screen.getAllByRole('row')[2], { key: 'Enter' }); expect(onOpen).toHaveBeenCalledExactlyOnceWith('r2');
 onOpen.mockClear();
 const select = screen.getByRole('checkbox', { name: 'Select saved' });
 fireEvent.click(select); fireEvent.keyDown(select, { key: ' ' });
 expect(onOpen).not.toHaveBeenCalled(); expect(screen.getByText('1 selected')).toBeTruthy();
 expect(screen.queryByRole('link', { name: 'saved' })).toBeNull();
});
it('shows the columns in order, with plain dataset text and none of the removed ones', async () => {
 renderHistory({ runs: vi.fn().mockResolvedValue({ runs: [summary()] }) });
 await screen.findByText('saved');
 expect(screen.getAllByRole('columnheader').map(header => header.textContent)).toEqual(['Select', 'Engine', 'Engine version', 'Dataset', 'Eval type', 'Model', 'Tier', 'Effort', 'Status']);
 const cells = within(screen.getByText('saved').closest('tr')!).getAllByRole('cell').map(cell => cell.textContent);
 expect(cells[1]).toBe('MITI 4.2.1'); expect(cells.slice(2, 4)).toEqual(['engine-v5abc123', 'saved']);
 expect(cells.slice(4)).toEqual(['miti', 'claude', 'sonnet', 'low', 'done']);
 expect(screen.getByText('saved').closest('a')).toBeNull();
 for (const gone of ['Date', 'Sessions', 'Failures', 'Cost', 'Settings', 'Actions']) expect(screen.queryByRole('columnheader', { name: gone })).toBeNull();
 expect(screen.queryByRole('button', { name: /Actions for/ })).toBeNull();
 expect(screen.queryByText(/saved runs searched/)).toBeNull();
});
it('resizes the history columns and keeps a resize handle on each header', async () => {
 renderHistory({ runs: vi.fn().mockResolvedValue({ runs: [summary()] }) });
 await screen.findByText('saved');
 const dataset = screen.getByRole('columnheader', { name: 'Dataset' });
 expect(screen.getAllByRole('separator')).toHaveLength(9);
 const before = parseFloat(dataset.style.width);
 fireEvent.keyDown(within(dataset).getByRole('separator'), { key: 'ArrowRight' });
 expect(parseFloat(dataset.style.width)).toBeGreaterThan(before);
});
it('detail names runs and labels unit configuration and repeated attempts in a compact table', async () => {
 const run = { ...detail(), name: 'Morning', combo: { model: 'claude', tier: 'sonnet', effort: 'high' }, combo_key: 'claude/sonnet/high', units: detail().units.map(unit => ({ ...unit, combo: { model: 'claude', tier: 'sonnet', effort: 'high' }, combo_key: 'claude/sonnet/high' })) };
 renderRunView({ saved: run });
 await screen.findByRole('heading', { name: 'Run - Morning' });
 const table = screen.getByRole('table');
 expect(table.textContent).toContain('sonnet'); expect(table.textContent).toContain('1 / 3'); expect(table.textContent).toContain('3 / 3');
 expect(screen.queryByText('Saved configuration and versions', { selector: 'summary' })).toBeNull();
});

it('a keyboard sort loads all history pages and orders the rows', async () => {
 const runs = vi.fn().mockResolvedValueOnce({ runs: [{ ...summary(), combo: { model: 'zeta', tier: 'sonnet', effort: 'low' } }], next_cursor: 'p2' })
   .mockResolvedValueOnce({ runs: [{ ...summary(), run_id: 'r2', combo: { model: 'alpha', tier: 'sonnet', effort: 'low' } }] });
 render(<History api={{ ...historyApi(), runs }} />);
 const model = await screen.findByRole('columnheader', { name: 'Model' });
 fireEvent.keyDown(model, { key: 'Enter' });
 await screen.findByText('2 runs');
 const ordered = () => screen.getAllByRole('row').slice(1).map(row => within(row).getByText(/^(alpha|zeta)$/).textContent);
 expect(ordered()).toEqual(['alpha', 'zeta']);
 fireEvent.keyDown(model, { key: ' ' });
 expect(ordered()).toEqual(['zeta', 'alpha']);
});
function historyApi() {
 const options = optionsFixture();
 options.engines[0].version = '4.2.1';
 return { ...createEvalApi('', vi.fn()), options: vi.fn().mockResolvedValue(options) };
}

function renderHistory(api: Partial<EvalApi>) {
 return render(<History api={{ ...historyApi(), ...api }} onOpen={vi.fn()} />);
}
/** Type a search and run it with Enter. */
function searchFor(text: string) {
 const box = screen.getByRole('searchbox', { name: 'Search history' });
 fireEvent.change(box, { target: { value: text } }); fireEvent.keyDown(box, { key: 'Enter' });
}
/** Open the filter row if needed, then check one option of one filter. */
function pickFilter(filter: string, option: string) {
 if (!screen.queryByRole('group', { name: 'Filters' })) fireEvent.click(screen.getByRole('button', { name: 'Filters' }));
 if (!screen.queryByRole('menuitemcheckbox', { name: option })) fireEvent.keyDown(screen.getByRole('button', { name: new RegExp(`^${filter}( \\d+)?$`) }), { key: 'Enter' });
 fireEvent.click(screen.getByRole('menuitemcheckbox', { name: option }));
}
it('automatically drains every history page for a filter and aborts the active page on unmount', async () => {
 let pageSignal: AbortSignal | undefined;
 const runs = vi.fn().mockResolvedValueOnce({ runs: [summary()], next_cursor: 'p2' })
   .mockResolvedValueOnce({ runs: [{ ...summary(), run_id: 'r2' }], next_cursor: 'p3' })
   .mockImplementationOnce((signal: AbortSignal) => { pageSignal = signal; return new Promise(() => {}); });
 const view = renderHistory({ runs });
 await screen.findByText('saved');
 pickFilter('Status', 'done');
 await screen.findByText('Loading full history for search, filters and sorting…');
 await waitFor(() => expect(runs).toHaveBeenCalledTimes(3));
 expect(runs.mock.calls.map(call => call[1])).toEqual([undefined, 'p2', 'p3']);
 view.unmount(); expect(pageSignal?.aborted).toBe(true);
});
it('full-history search keeps partial rows on a failed page and retries the same cursor', async () => {
 const runs = vi.fn().mockResolvedValueOnce({ runs: [summary()], next_cursor: 'p2' })
   .mockRejectedValueOnce(new Error('Page unavailable'))
   .mockResolvedValueOnce({ runs: [{ ...summary(), run_id: 'r2' }], next_cursor: null });
 renderHistory({ runs });
 await screen.findByText('saved');
 searchFor('saved');
 expect((await screen.findByRole('alert')).textContent).toContain('Results are incomplete');
 expect(screen.getAllByText('saved')).toHaveLength(1);
 fireEvent.click(screen.getByRole('button', { name: 'Retry history' }));
 await screen.findByText('2 runs');
 expect(screen.getAllByText('saved')).toHaveLength(2);
 expect(runs.mock.calls.map(call => call[1])).toEqual([undefined, 'p2', 'p2']);
});
it('config omits private run references and offers manual copying on clipboard failure', async () => {
 const run = { ...detail(), output_ref: 'private-storage-location', description: '<script>unsafe</script>' };
 Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: vi.fn().mockRejectedValue(new Error('denied')) } });
 renderRunView({ saved: run });
 fireEvent.click(await screen.findByRole('button', { name: 'Config' }));
 const dialog = screen.getByRole('dialog');
 fireEvent.click(within(dialog).getByRole('button', { name: 'Show raw JSON' }));
 expect(dialog.textContent).not.toContain('private-storage-location');
 expect(within(dialog).getByRole('textbox').textContent).toContain('<script>unsafe</script>');
 expect(document.querySelector('script')).toBeNull();
 fireEvent.click(within(dialog).getByRole('button', { name: 'Copy' }));
 await screen.findByText('Could not copy. Expand the raw JSON and select it to copy manually.');
});

it.each(['Escape', 'Close'])('restores focus to detail Config after %s dismissal', async dismissal => {
 renderRunView();
 const trigger = await screen.findByRole('button', { name: 'Config' });
 trigger.focus(); fireEvent.click(trigger);
 const dialog = await screen.findByRole('dialog');
 await waitFor(() => expect(dialog.contains(document.activeElement)).toBe(true));
 if (dismissal === 'Escape') fireEvent.keyDown(document.activeElement!, { key: 'Escape' });
 else fireEvent.click(within(dialog).getByRole('button', { name: 'Close' }));
 await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
 await waitFor(() => expect(document.activeElement).toBe(trigger));
});
it('deleteRun posts confirm_run_id to /runs/{id}/delete', async () => {
 const fetcher = vi.fn<typeof fetch>().mockResolvedValue(Response.json({ run_id: 'r 1', status: 'deleting' }, { status: 202 }));
 await createEvalApi('https://x', fetcher).deleteRun('r 1');
 const request = fetcher.mock.calls[0][0] as Request;
 expect(request.url).toBe('https://x/v1/runs/r%201/delete');
 expect(request.method).toBe('POST');
 expect(await request.json()).toEqual({ confirm_run_id: 'r 1' });
});
it.each(['done','partial','queued','running','failed','cancelled','deleting'] as const)('offers Compare only with finished results: %s',async status=>{
 const run={...detail(status),run_id:`entry-${status}`};
 const view=renderRunView({ saved: run });
 await act(async()=>{});
 if(status==='done'||status==='partial'||status==='cancelled'){
  const link=screen.getByRole('link',{name:'Compare'});expect(link.getAttribute('href')).toContain(`view=compare&runs=entry-${status}&tab=overview`);fireEvent.click(link);expect(currentLocation()).toContain(`runs=entry-${status}`);
 }else{expect(screen.queryByRole('link',{name:'Compare'})).toBeNull();const off=screen.getByRole('button',{name:'Compare'});expect((off as HTMLButtonElement).disabled).toBe(true);expect(off.getAttribute('title')).toBe('Compare opens when the run has finished results');}
 view.unmount();
});

it('compares up to four finished runs and lets Compare validate session identity', async () => {
 const rows: RunSummary[] = [
  { ...summary(), run_id: 'a', name: 'a' },
  { ...summary(), run_id: 'b', name: 'b', status: 'partial', failed_units: 2 },
  { ...summary(), run_id: 'c', name: 'c', status: 'cancelled', done_units: 1, repeats: 1, engine_version: 4 },
  { ...summary(), run_id: 'd', name: 'd' },
  { ...summary(), run_id: 'e', name: 'e' },
  { ...summary(), run_id: 'other', name: 'other', session_set_hash: 'different' },
  { ...summary(), run_id: 'active', name: 'active', status: 'running' },
  { ...summary(), run_id: 'empty', name: 'empty', done_units: 0 },
  { ...summary(), run_id: 'failed', name: 'failed', status: 'failed', done_units: 0 },
 ];
 const api = { ...historyApi(), runs: vi.fn().mockResolvedValue({ runs: rows }) };
 render(<History api={api} onOpen={vi.fn()} />);
 const select = (name: string) => screen.getByRole('checkbox', { name: `Select ${name}` });
 const compare = await screen.findByRole('button', { name: 'Compare' });
 expect((compare as HTMLButtonElement).disabled).toBe(true);
 expect(select('active').getAttribute('aria-disabled')).toBe('true');
 for (const id of ['empty', 'failed']) expect(select(id).getAttribute('aria-disabled')).toBe('false');
 fireEvent.click(select('a'));
 expect(select('other').getAttribute('aria-disabled')).toBe('false');
 expect(select('other').getAttribute('title')).toBeNull();
 fireEvent.click(select('other'));
 expect(select('other').getAttribute('aria-checked')).toBe('true');
 expect(screen.getByText('2 selected')).toBeTruthy();
 for (const id of ['b', 'c']) fireEvent.click(select(id));
 expect(screen.getByText('4 selected')).toBeTruthy();
 fireEvent.click(select('e'));
 expect((compare as HTMLButtonElement).disabled).toBe(true);
 expect(compare.getAttribute('title')).toBe('Compare up to 4 runs');
 fireEvent.click(select('c'));
 expect((compare as HTMLButtonElement).disabled).toBe(false);
 const originalUrl = window.location.href;
 try {
  fireEvent.click(compare);
  const params = new URLSearchParams(currentLocation().split('?')[1]);
  expect(params.get('view')).toBe('compare');
  expect(params.get('runs')).toBe('a,other,b,e');
  expect(params.has('run')).toBe(false);
  expect(params.has('launch')).toBe(false);
 } finally {
  window.history.replaceState({}, '', originalUrl);
 }
});

it.each([
 ['done', 3, true], ['partial', 1, true], ['cancelled', 1, true], ['cancelled', 0, false],
 ['failed', 0, false], ['queued', 0, false], ['running', 1, false], ['deleting', 1, false],
] as const)('opens %s (%i done) at the appropriate destination', async (status, done_units, compare) => {
 const onOpen = vi.fn();
 const api = { ...historyApi(), runs: vi.fn().mockResolvedValue({ runs: [{ ...summary(), status, done_units }] }) };
 render(<History api={api} onOpen={onOpen} />);
 fireEvent.click(await screen.findByText('saved'));
 if (compare) {
  const params = new URLSearchParams(currentLocation().split('?')[1]);
  expect(params.get('view')).toBe('compare'); expect(params.get('runs')).toBe('r1');
  expect(params.has('run')).toBe(false); expect(params.has('launch')).toBe(false);
  expect(onOpen).not.toHaveBeenCalled();
 } else {
  expect(onOpen).toHaveBeenCalledExactlyOnceWith('r1'); expect(currentLocation()).toBe('/');
 }
});

it('retries history and catalog failures through the History error state', async () => {
  const runs = vi.fn().mockRejectedValueOnce(new Error('History unavailable')).mockResolvedValue({ runs: [summary()] });
  const options = vi.fn().mockRejectedValueOnce(new Error('Options unavailable')).mockResolvedValue(optionsFixture());
  render(<History api={{ ...historyApi(), runs, options }} />);
  expect(await screen.findByText('History unavailable')).toBeTruthy();
  expect(options).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: 'Retry history' }));
  expect(await screen.findByText('Options unavailable')).toBeTruthy();
  expect(screen.queryByRole('table', { name: 'Run history' })).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: 'Retry history' }));
  expect(await screen.findByText('saved')).toBeTruthy();
  expect(screen.getByText('1 run')).toBeTruthy();
  expect(runs).toHaveBeenCalledTimes(2);
  expect(options).toHaveBeenCalledTimes(2);
  expect(screen.queryByRole('alert')).toBeNull();
});

it('maps Engine to the protocol of the run engine and Eval type to the run engine itself', async () => {
  const runs = [
    { ...summary(), run_id: 'c1' },
    { ...summary(), run_id: 'j1', engine: 'miti-jev' },
    { ...summary(), run_id: 'd1', task: 'clinician_detection' as const, engine: 'clinician-detect' },
  ];
  const catalog = optionsFixture(['miti', 'miti-jev']);
  catalog.engines.forEach(engine => { engine.version = '4.2.1'; });
  const api = { ...historyApi(), runs: vi.fn().mockResolvedValue({ runs }), options: vi.fn().mockResolvedValue(catalog) };
  render(<History api={api} />);
  await screen.findByText('3 runs');
  const rowOf = (id: string) => screen.getAllByRole('row').slice(1)[['c1', 'j1', 'd1'].indexOf(id)];
  expect(within(rowOf('c1')).getAllByRole('cell').slice(1, 5).map(cell => cell.textContent)).toEqual(['MITI 4.2.1', 'engine-v5abc123', 'saved', 'miti']);
  expect(within(rowOf('j1')).getAllByRole('cell')[1].textContent).toBe('MITI 4.2.1');
  expect(within(rowOf('j1')).getAllByRole('cell')[4].textContent).toBe('miti-jev');
  expect(within(rowOf('d1')).getAllByRole('cell')[1].textContent).toBe('—');
  expect(within(rowOf('d1')).getAllByRole('cell')[4].textContent).toBe('clinician-detect');
  pickFilter('Eval', 'clinician-detect');
  expect(screen.getByText('1 run')).toBeTruthy();
  expect(screen.getAllByRole('menuitemcheckbox').map(option => option.textContent)).toEqual(['clinician-detect', 'miti', 'miti-jev']);
});

it('opens and selects terminal detection failures while active detection stays in Run', async () => {
  const onOpen = vi.fn();
  const detection = { ...summary(), task: 'clinician_detection' as const, engine: 'clinician-detect', done_units: 0, failed_units: 1 };
  const failed = { ...detection, run_id: 'failed-detection', name: 'Failed detection', status: 'failed' as const };
  const running = { ...detection, run_id: 'active-detection', name: 'Active detection', status: 'running' as const };
  const api = { ...historyApi(), runs: vi.fn().mockResolvedValue({ runs: [failed, running] }) };
  render(<History api={api} onOpen={onOpen} />);
  const failedSelect = await screen.findByRole('checkbox', { name: 'Select Failed detection' });
  const activeSelect = screen.getByRole('checkbox', { name: 'Select Active detection' });
  fireEvent.click(failedSelect.closest('tr')!.querySelectorAll('td')[3]);
  expect(currentLocation()).toContain('view=compare');
  fireEvent.click(activeSelect.closest('tr')!.querySelectorAll('td')[3]);
  expect(onOpen).toHaveBeenCalledExactlyOnceWith('active-detection');
  expect(activeSelect.getAttribute('aria-disabled')).toBe('true');
  fireEvent.click(failedSelect);
  fireEvent.click(screen.getByRole('button', { name: 'Compare' }));
  expect(currentLocation()).toContain('runs=failed-detection');
});
