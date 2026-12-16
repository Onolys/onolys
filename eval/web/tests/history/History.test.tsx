// @vitest-environment jsdom
import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { currentLocation, render } from 'tests/helpers/testRender';
import type { ComponentProps } from 'react';
import { afterEach, expect, it, vi } from 'vitest';
import { History } from '@/history/History';
import { RunView } from '@/run/RunView';
import { createEvalApi, type EvalApi, type RunDetail, type RunSummary } from '@/api';
afterEach(() => { cleanup(); vi.useRealTimers(); });
const combo = { model: 'claude', tier: 'sonnet', effort: 'low' };
const unitMetadata = { combo, combo_key: 'claude/sonnet/low', repeat: 0, error_code: null };
const summary = (): RunSummary => ({ can_manage: true, created_by: 'owner', creator_key: 'private-digest', protocol_version: '4.2.1', error_code: null, run_id: 'r1', status: 'done', created_at: '2026-11-23T10:00:00Z', input: { dataset_id: 'saved', session_ids: ['s1'] }, launch_id: 'launch', task: 'coding', engine: 'miti', combo, combo_key: 'claude/sonnet/low', session_count: 1, session_set_hash: 'hash', repeats: 3, total_units: 4, completed_units: 4, done_units: 3, failed_units: 1, cancelled_units: 0, usage: { input_tokens: 10, output_tokens: 4 }, cost_usd_est: .012, unpriced_units: 1, engine_version: 5, engine_git_sha: 'abc123', eval_git_sha: 'eval-sha' });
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
it('keeps the unit output retry visible and disabled until it settles', async () => {
  let finish!: (value: unknown) => void;
  const output = vi.fn().mockRejectedValueOnce(new Error('Output unavailable')).mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  renderRunView({ output });
  await act(async () => {});
  fireEvent.click(unitRow());
  const retry = await screen.findByRole('button', { name: 'Retry JSON' }) as HTMLButtonElement;
  fireEvent.click(retry);
  expect(retry.getAttribute('aria-busy')).toBe('true');
  expect(retry.disabled).toBe(true);
  expect(screen.getByRole('button', { name: 'Retry JSON' })).toBe(retry);
  await act(async () => finish({ stored: true }));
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
  expect(unitRow().getAttribute('tabindex')).toBe('0');
  await act(async () => { await vi.advanceTimersByTimeAsync(6000); });
  expect(run).toHaveBeenCalledTimes(2);
});
it('shows a pending cancellation retry on the confirmation button', async () => {
  let finish!: (result: Awaited<ReturnType<EvalApi['cancel']>>) => void;
  const cancel = vi.fn().mockRejectedValueOnce(new Error('Cancellation unavailable')).mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  renderRunView({ saved: detail('running'), cancel });
  fireEvent.click(await screen.findByRole('button', { name: 'Cancel run' }));
  const dialog = within(screen.getByRole('alertdialog'));
  fireEvent.click(dialog.getByRole('button', { name: 'Cancel run' }));
  const retry = await dialog.findByRole('button', { name: 'Retry cancellation' }) as HTMLButtonElement;
  fireEvent.click(retry);
  expect(retry.getAttribute('aria-busy')).toBe('true');
  expect(retry.disabled).toBe(true);
  expect(dialog.getByRole('button', { name: 'Retry cancellation' })).toBe(retry);
  await act(async () => finish({ run_id: 'r1', status: 'running' }));
  expect(screen.queryByRole('alertdialog')).toBeNull();
});
it('keeps polling after cancellation while in-flight work runs, then shows final outputs and costs', async () => {
  vi.useFakeTimers();
  const pending = { ...detail('running'), completed_units: 0, units: [{ ...detail().units[0], status: 'running' as const }], cost_usd_est: 0 };
  const done = { ...detail('done'), cost_usd_est: 0.25 };
  const run = vi.fn().mockResolvedValueOnce(pending).mockResolvedValueOnce(pending).mockResolvedValue(done);
  const cancel = vi.fn().mockResolvedValue({ run_id: 'r1', status: 'running' });
  renderRunView({ run, cancel });
  await act(async () => {});
  expect(unitRow().getAttribute('tabindex')).toBe('0');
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
  expect(screen.queryByText('Cancelling')).toBeNull();
});
it('stops polling a structured HTTP 404 until an explicit retry', async () => {
  vi.useFakeTimers(); const fetcher = vi.fn<typeof fetch>().mockResolvedValue(new Response('{"error":{"code":"not_found","message":"Resource not found."}}', { status: 404 }));
  renderRunView({ ...createEvalApi('', fetcher), runId: 'missing' }); await act(async () => {});
  await act(async () => { await vi.advanceTimersByTimeAsync(90000); }); expect(fetcher).toHaveBeenCalledTimes(1);
  expect(screen.getByRole('alert').textContent).not.toContain('Still trying');
  fireEvent.click(screen.getByRole('button', { name: 'Retry run status' })); await act(async () => {}); expect(fetcher).toHaveBeenCalledTimes(2);
});
it('aborts stale history requests on API change and ignores late results', async () => {
  let resolve!: (value: { runs: RunSummary[] }) => void;
  const old = { ...historyApi(), runs: vi.fn().mockImplementation(() => new Promise(r => { resolve = r; })) };
  const view = render(<History api={old} />);
  const fresh = { ...historyApi(), runs: vi.fn().mockResolvedValue({ runs: [{ ...summary(), run_id: 'fresh' }] }) };
  view.rerender(<History api={fresh} />); await screen.findByText('saved');
  expect(old.runs.mock.calls[0][0].aborted).toBe(true);
  await act(async () => { resolve({ runs: [summary()] }); }); expect(screen.getAllByText('saved')).toHaveLength(1);
  fireEvent.click(screen.getByText('saved')); expect(currentLocation()).toBe('/?run=fresh');
});
it('shows the protocol and short SHA with the full SHA as hover text', async () => {
 const sha = 'abcdef0123456789abcdef0123456789abcdef01';
 const onOpen = vi.fn();
 render(<History api={{ ...historyApi(), runs: vi.fn().mockResolvedValue({ runs: [{ ...summary(), status: 'running' as const, engine_git_sha: sha }] }) }} onOpen={onOpen} />);
 const version = await screen.findByText('#abcdef0');
 const cell = version.closest('td');
 expect(cell?.textContent).toBe('MITI 4.2.1#abcdef0');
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

it('history searches the complete saved configuration for every returned run without fetching details', async () => {
 const remote = { ...summary(), run_id: 'remote', name: 'Evening', description: 'Rare metadata', combo: { model: 'gemini', tier: 'pro', effort: 'high' }, combo_key: 'gemini/pro/high', eval_git_sha: 'different-eval-sha' };
 const api = { ...historyApi(), runs: vi.fn().mockResolvedValue({ runs: [summary(), remote] }), run: vi.fn() };
 render(<History api={api} onOpen={vi.fn()} />);
 await screen.findByText('2 runs');
 searchFor('RARE METADATA');
 await screen.findByRole('checkbox', { name: 'Select Evening' });
 expect(api.runs).toHaveBeenCalledTimes(1); expect(api.run).not.toHaveBeenCalled();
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
it('keeps the filters closed until the filter button is clicked and keeps filters for hidden setting dimensions', async () => {
 renderHistory({ runs: vi.fn().mockResolvedValue({ runs: [summary()] }) });
 await screen.findByText('saved');
 expect(screen.queryByRole('group', { name: 'Filters' })).toBeNull();
 fireEvent.click(screen.getByRole('button', { name: 'Filters' }));
 const group = screen.getByRole('group', { name: 'Filters' });
 expect(within(group).getAllByRole('button').map(button => button.textContent)).toEqual(['User 1', 'Dataset', 'Engine', 'Engine version', 'Type', 'Model', 'Tier', 'Effort', 'Status']);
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
it('opens Run details from any cell or the keyboard while keeping the checkbox and menu independent', async () => {
 const onOpen = vi.fn();
 render(<History api={{ ...historyApi(), runs: vi.fn().mockResolvedValue({ runs: [summary()] }) }} onOpen={onOpen} />);
 const dataset = await screen.findByRole('cell', { name: 'saved' });
 const row = dataset.closest('tr')!;
 expect(row.tabIndex).toBe(0);
 expect(within(row).queryByRole('link')).toBeNull();
 fireEvent.click(within(row).getByText('done'));
 fireEvent.click(dataset);
 fireEvent.keyDown(row, { key: 'Enter' });
 fireEvent.keyDown(row, { key: ' ' });
 expect(onOpen.mock.calls).toEqual([['r1'], ['r1'], ['r1'], ['r1']]);
 fireEvent.click(screen.getByRole('checkbox', { name: 'Select saved' }));
 expect(screen.getByText('1 selected')).toBeTruthy();
 const actions = within(row).getByRole('button', { name: 'Actions for saved' });
 fireEvent.keyDown(actions, { key: 'Enter' });
 expect(screen.getAllByRole('menuitem').map(item => item.textContent)).toEqual(['Open run', 'Compare', 'Re-run', 'Delete']);
 expect(onOpen).toHaveBeenCalledTimes(4);
 fireEvent.click(screen.getByRole('menuitem', { name: 'Compare' }));
 expect(currentLocation()).toContain('runs=r1');
 expect(onOpen).toHaveBeenCalledTimes(4);
 fireEvent.keyDown(actions, { key: 'Enter' });
 fireEvent.click(screen.getByRole('menuitem', { name: 'Open run' }));
 expect(onOpen).toHaveBeenCalledTimes(5);
});
it('reruns an owned failure through the row menu and opens the new run', async () => {
 const failed = { ...summary(), name: 'Failed run', status: 'failed' as const, done_units: 0 };
 const rerun = vi.fn().mockResolvedValue({ run_id: 'rerun' });
 const onOpen = vi.fn();
 render(<History api={{ ...historyApi(), runs: vi.fn().mockResolvedValue({ runs: [failed] }), rerun }} onOpen={onOpen} />);
 const actions = await screen.findByRole('button', { name: 'Actions for Failed run' });
 fireEvent.keyDown(actions, { key: 'Enter' });
 expect(screen.queryByRole('menuitem', { name: 'Compare' })).toBeNull();
 fireEvent.click(screen.getByRole('menuitem', { name: 'Re-run' }));
 await waitFor(() => expect(onOpen).toHaveBeenCalledExactlyOnceWith('rerun'));
 expect(rerun).toHaveBeenCalledExactlyOnceWith('r1');
});
it('cancels an owned active run through the row menu and refreshes its row', async () => {
 const active = { ...detail('running'), name: 'Active run' };
 const cancel = vi.fn().mockResolvedValue({ status: 'running' });
 const onOpen = vi.fn();
 render(<History api={{ ...historyApi(), runs: vi.fn().mockResolvedValue({ runs: [active] }), cancel, run: vi.fn().mockResolvedValue(active) }} onOpen={onOpen} />);
 const actions = await screen.findByRole('button', { name: 'Actions for Active run' });
 fireEvent.keyDown(actions, { key: 'Enter' });
 fireEvent.click(screen.getByRole('menuitem', { name: 'Cancel run' }));
 const confirmation = await screen.findByRole('alertdialog');
 fireEvent.click(within(confirmation).getByRole('button', { name: 'Cancel run' }));
 await waitFor(() => expect(document.activeElement).toBe(actions));
 expect(screen.getByText('Cancelled — runs already in progress will finish; no new runs start.')).toBeTruthy();
 expect(cancel).toHaveBeenCalledExactlyOnceWith('r1');
 expect(onOpen).not.toHaveBeenCalled();
});
it('shows Name, User and Dataset first and stacks the engine and model settings', async () => {
 const named = { ...summary(), name: 'Morning', combo: { model: 'claude', tier: 'claude-sonnet-5-5', effort: 'low' } };
 renderHistory({ runs: vi.fn().mockResolvedValue({ runs: [named] }) });
 const dataset = await screen.findByRole('cell', { name: 'saved' });
 expect(screen.getAllByRole('columnheader').map(header => header.textContent)).toEqual(['Select', 'Name', 'User', 'Dataset', 'Engine', 'Type', 'Model', 'Status', 'Actions']);
 const cells = within(dataset.closest('tr')!).getAllByRole('cell');
 expect(cells.slice(1, -1).map(cell => cell.textContent)).toEqual(['Morning', 'owner', 'saved', 'MITI 4.2.1#abc123', 'miti', 'ClaudeSonnet-5.5Low', 'done']);
 expect(within(cells.at(-1)!).getByRole('button', { name: 'Actions for Morning' })).toBeTruthy();
 expect(screen.queryByText(/saved runs searched/)).toBeNull();
});
it.each(['Sonnet-5.5', '#abcdef0', 'claude-sonnet-5-5'])('finds the same run using its visible or saved setting %s', async query => {
 const named = { ...summary(), run_id: 'matching', name: 'Morning', engine_git_sha: 'abcdef0123', combo: { model: 'claude', tier: 'claude-sonnet-5-5', effort: 'low' } };
 renderHistory({ runs: vi.fn().mockResolvedValue({ runs: [summary(), named] }) });
 await screen.findByText('2 runs');
 searchFor(query);
 expect(screen.getByText('1 run')).toBeTruthy();
 expect(screen.getByRole('cell', { name: 'Morning' })).toBeTruthy();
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

it('a keyboard sort orders all returned runs without extra requests', async () => {
 const runs = vi.fn().mockResolvedValue({ runs: [{ ...summary(), combo: { model: 'zeta', tier: 'sonnet', effort: 'low' } }, { ...summary(), run_id: 'r2', combo: { model: 'alpha', tier: 'sonnet', effort: 'low' } }] });
 render(<History api={{ ...historyApi(), runs }} />);
 const model = await screen.findByRole('columnheader', { name: 'Model' });
 fireEvent.keyDown(model, { key: 'Enter' });
 const ordered = () => screen.getAllByRole('row').slice(1).map(row => within(row).getByText(/^(alpha|zeta)$/).textContent);
 expect(ordered()).toEqual(['alpha', 'zeta']);
 fireEvent.keyDown(model, { key: ' ' });
 expect(ordered()).toEqual(['zeta', 'alpha']);
 expect(runs).toHaveBeenCalledTimes(1);
});
function historyApi() {
 return { ...createEvalApi('', vi.fn()), options: vi.fn() };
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
it('includes late directory entries and other creators in filter choices and count', async () => {
 const firstRuns = Array.from({ length: 101 }, (_, i) => ({ ...summary(), run_id: `r${i}`, name: `Mine ${i}` }));
 const rows = [...firstRuns, { ...summary(), run_id: 'external', name: 'Other run', can_manage: false, created_by: 'sam', creator_key: 'opaque-a', combo: { model: 'unique', tier: 'pro', effort: 'low' } },
  { ...summary(), run_id: 'same-name', name: 'Another run', can_manage: false, created_by: 'sam', creator_key: 'opaque-b' }];
 const runs = vi.fn().mockResolvedValue({ runs: rows });
 renderHistory({ runs });
 await screen.findByText('101 runs');
 expect(screen.queryByRole('checkbox', { name: 'Select Other run' })).toBeNull();
 pickFilter('Model', 'unique');
 expect(screen.getByText('0 runs')).toBeTruthy();
 pickFilter('User', 'sam (1)');
 expect(screen.getByRole('checkbox', { name: 'Select Other run' })).toBeTruthy();
 pickFilter('User', 'My runs');
 expect(screen.getByText('1 run')).toBeTruthy();
 pickFilter('Model', 'unique');
 expect(screen.queryByRole('checkbox', { name: 'Select Another run' })).toBeNull();
 pickFilter('User', 'sam (1)');
 expect(screen.getByText('103 runs')).toBeTruthy();
 expect(screen.getByRole('checkbox', { name: 'Select Another run' })).toBeTruthy();
 expect(screen.queryByRole('button', { name: 'Load more' })).toBeNull();
 expect(runs).toHaveBeenCalledTimes(1);
});
it('keeps the My runs option selected when the signed-in user owns zero runs', async () => {
 renderHistory({ runs: vi.fn().mockResolvedValue({ runs: [{ ...summary(), can_manage: false, created_by: 'Other user', creator_key: 'opaque-key' }] }) });
 await screen.findByText('0 runs');
 pickFilter('User', 'My runs');
 expect(screen.getByText('1 run')).toBeTruthy();
 expect(screen.getByText('saved')).toBeTruthy();
 expect(document.body.textContent).not.toContain('opaque-key');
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
 const controller = new AbortController();
 await createEvalApi('https://x', fetcher).deleteRun('r 1', controller.signal);
 const request = fetcher.mock.calls[0][0] as Request;
 expect(request.url).toBe('https://x/v1/runs/r%201/delete');
 expect(request.method).toBe('POST');
 expect(await request.json()).toEqual({ confirm_run_id: 'r 1' });
 controller.abort();
 expect(request.signal.aborted).toBe(true);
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

it('compares up to four compatible runs and still allows bulk delete across datasets', async () => {
 const rows: RunSummary[] = [
  { ...summary(), run_id: 'a', name: 'a' },
  { ...summary(), run_id: 'b', name: 'b', status: 'partial', failed_units: 2 },
  { ...summary(), run_id: 'c', name: 'c', status: 'cancelled', done_units: 1, repeats: 1, engine_version: 4 },
  { ...summary(), run_id: 'd', name: 'd' },
  { ...summary(), run_id: 'e', name: 'e' },
  { ...summary(), run_id: 'other', name: 'other', input: { dataset_id: 'other', session_ids: ['s1'] } },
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
 expect(compare).toHaveProperty('disabled', true);
 expect(screen.getByText('Choose runs from the same dataset')).toBeTruthy();
 expect(screen.getByRole('button', { name: 'Delete' })).toHaveProperty('disabled', false);
 fireEvent.click(select('other'));
 for (const id of ['b', 'c', 'd']) fireEvent.click(select(id));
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
  expect(params.get('runs')).toBe('a,b,d,e');
  expect(params.has('run')).toBe(false);
  expect(params.has('launch')).toBe(false);
 } finally {
  window.history.replaceState({}, '', originalUrl);
 }
});

it.each(['done', 'partial', 'cancelled', 'failed', 'queued', 'running', 'deleting'] as const)('opens Run details from a %s row', async status => {
 const api = { ...historyApi(), runs: vi.fn().mockResolvedValue({ runs: [{ ...summary(), status }] }) };
 render(<History api={api} />);
 const link = await screen.findByRole('cell', { name: 'saved' });
 fireEvent.click(link);
 const params = new URLSearchParams(currentLocation().split('?')[1]);
 expect(params.get('run')).toBe('r1');
 expect(params.has('runs')).toBe(false);
});

it('retries a failed directory request without loading the options catalog', async () => {
  const runs = vi.fn().mockRejectedValueOnce(new Error('History unavailable')).mockResolvedValue({ runs: [summary()] });
  const api = { ...historyApi(), runs };
  render(<History api={api} />);
  expect(await screen.findByText('History unavailable')).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: 'Retry history' }));
  expect(await screen.findByRole('cell', { name: 'saved' })).toBeTruthy();
  expect(screen.getByText('1 run')).toBeTruthy();
  expect(runs).toHaveBeenCalledTimes(2);
  expect(api.options).not.toHaveBeenCalled();
  expect(screen.queryByRole('alert')).toBeNull();
});

it('uses saved versions and makes detection and missing protocol versions filterable', async () => {
  const runs = [
    { ...summary(), run_id: 'c1' },
    { ...summary(), run_id: 'j1', protocol_version: null, engine: 'miti-jev' },
    { ...summary(), run_id: 'd1', protocol_version: null, task: 'clinician_detection' as const, engine: 'clinician-detect' },
  ];
  const api = { ...historyApi(), runs: vi.fn().mockResolvedValue({ runs }) };
  render(<History api={api} />);
  await screen.findByText('3 runs');
  const engines = screen.getAllByRole('row').slice(1).map(row => within(row).getAllByRole('cell')[4].textContent);
  expect(engines).toEqual(['MITI 4.2.1#abc123', 'Unknown version#abc123', 'Clinician detection#abc123']);
  pickFilter('Engine', 'Unknown version');
  expect(screen.getByText('1 run')).toBeTruthy();
  pickFilter('Engine', 'Unknown version');
  pickFilter('Type', 'clinician-detect');
  expect(screen.getByText('1 run')).toBeTruthy();
  expect(screen.getAllByRole('menuitemcheckbox').map(option => option.textContent)).toEqual(['clinician-detect', 'miti', 'miti-jev']);
});

it('records whether a single run was opened from History or the Run detail', async () => {
 const run = { ...detail(), name: 'Selected run' };
 const api = { ...historyApi(), runs: vi.fn().mockResolvedValue({ runs: [run] }), run: vi.fn().mockResolvedValue(run) };
 const history = render(<History api={api} />, { route: '/?view=history&source=history' });
 fireEvent.click(await screen.findByRole('checkbox', { name: 'Select Selected run' }));
 fireEvent.click(screen.getByRole('button', { name: 'Compare' }));
 const fromHistory = currentLocation();
 history.unmount();
 render(<RunView api={api} runId={run.run_id} />, { route: '/?run=r1&source=history' });
 const compareLink = await screen.findByRole('link', { name: 'Compare' });
 const historyParams = new URL(fromHistory, 'https://eval.test').searchParams;
 const runParams = new URL(compareLink.getAttribute('href')!, 'https://eval.test').searchParams;
 expect(historyParams.get('origin')).toBe('history');
 expect(runParams.get('origin')).toBe('run');
 expect(runParams.get('originRun')).toBe(run.run_id);
 expect(runParams.get('runs')).toBe(historyParams.get('runs'));
 expect(historyParams.get('source')).toBe('history');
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
  fireEvent.click(failedSelect.closest('tr')!);
  fireEvent.click(activeSelect.closest('tr')!);
  expect(onOpen.mock.calls).toEqual([['failed-detection'], ['active-detection']]);
  expect(activeSelect.getAttribute('aria-disabled')).toBe('true');
  fireEvent.click(failedSelect);
  fireEvent.click(screen.getByRole('button', { name: 'Compare' }));
  expect(currentLocation()).toContain('runs=failed-detection');
});


it('shows a zero footer after an empty directory loads', async () => {
 renderHistory({ runs: vi.fn().mockResolvedValue({ runs: [] }) });
 await screen.findByText('0 runs');
 expect(screen.getByText('No saved runs yet.')).toBeTruthy();
});


it('observes queued deletion in the directory and stops after the outcome is known', async () => {
 vi.useFakeTimers();
 const pending = { ...summary(), status: 'deleting' as const };
 const runs = vi.fn().mockResolvedValueOnce({ runs: [pending] }).mockResolvedValue({ runs: [] });
 renderHistory({ runs });
 await act(async () => {});
 expect(screen.getByText('Deleting')).toBeTruthy();
 expect(runs).toHaveBeenCalledTimes(1);
 await act(async () => vi.advanceTimersByTimeAsync(3000));
 expect(screen.getByText('0 runs')).toBeTruthy();
 await act(async () => vi.advanceTimersByTimeAsync(9000));
 expect(runs).toHaveBeenCalledTimes(2);
});

it('shows terminal deletion failure, offers an owner retry and stops polling that run', async () => {
 vi.useFakeTimers();
 const failed = { ...summary(), status: 'deleting' as const, delete_error: 'upstream_unavailable' };
 const runs = vi.fn().mockResolvedValue({ runs: [failed] });
 renderHistory({ runs });
 await act(async () => {});
 expect(screen.getByText('Deletion failed')).toBeTruthy();
 const checkbox = screen.getByRole('checkbox', { name: 'Select saved' });
 expect(checkbox.getAttribute('aria-disabled')).toBe('false');
 fireEvent.click(checkbox);
 expect((screen.getByRole('button', { name: 'Delete' }) as HTMLButtonElement).disabled).toBe(false);
 await act(async () => vi.advanceTimersByTimeAsync(9000));
 expect(runs).toHaveBeenCalledTimes(1);
});
