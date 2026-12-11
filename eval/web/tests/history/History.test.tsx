// @vitest-environment jsdom
import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { currentLocation, render } from 'tests/helpers/testRender';
import type { ComponentProps } from 'react';
import { afterEach, expect, it, vi } from 'vitest';
import { History } from '@/history/History';
import { RunView } from '@/run/RunView';
import { ApiError, createEvalApi, type EvalApi, type RunDetail, type RunSummary } from '@/api';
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
  fireEvent.click(screen.getByRole('button', { name: 'View JSON' }));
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
  fireEvent.click(screen.getByRole('button', { name: 'View JSON' }));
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
  fireEvent.click(screen.getByRole('button', { name: 'View JSON' }));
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
  expect(screen.queryByRole('button', { name: 'View JSON' })).toBeNull();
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
  expect(screen.queryByRole('button', { name: 'View JSON' })).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: 'Cancel run' }));
  fireEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Cancel run' }));
  await act(async () => {});
  expect(run).toHaveBeenCalledTimes(2);
  await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
  expect(run).toHaveBeenCalledTimes(3);
  expect(screen.getByRole('status', { name: 'Run status' }).textContent).toBe('Done3 of 4 done1 failed0 cancelled');
  expect(screen.getByRole('button', { name: 'View JSON' })).toBeTruthy();
  expect(screen.getByText(/~\$0.2500/)).toBeTruthy();
  await act(async () => { await vi.advanceTimersByTimeAsync(9000); });
  expect(run).toHaveBeenCalledTimes(3);
});
it('history Re-run posts the saved id and opens the new run directly', async () => {
 const onOpen = vi.fn();
 const rerun = vi.fn().mockResolvedValue({ run_id: 'new', launch_id: 'next', status: 'queued', engine: 'miti', combo_key: 'claude/sonnet/low' });
 const api = { ...createEvalApi('', vi.fn()), runs: vi.fn().mockResolvedValue({ runs: [summary()] }), rerun };
 render(<History api={api} onOpen={onOpen} />);
 await openActions();
 fireEvent.click(await screen.findByRole('menuitem', { name: 'Re-run' }));
 await waitFor(() => expect(onOpen).toHaveBeenCalledExactlyOnceWith('new'));
 expect(rerun).toHaveBeenCalledExactlyOnceWith('r1');
 expect(screen.queryByRole('dialog')).toBeNull();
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
  await screen.findByRole('link', { name: 'saved' });
  fireEvent.click(screen.getByRole('button', { name: 'Load more' })); await screen.findByText('offline');
  expect(screen.getAllByRole('link', { name: 'saved' })[0]).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: 'Retry history' })); await act(async () => {});
  expect(screen.getAllByRole('link', { name: 'saved' }).map(link => link.getAttribute('href'))).toEqual(['/?run=r1', '/?run=r2']);
  expect(runs.mock.calls[1][1]).toBe('page2'); expect(runs.mock.calls[2][1]).toBe('page2');
  expect(screen.getAllByRole('link', { name: 'saved' })[0]).toBeTruthy(); expect(screen.queryByRole('button', { name: 'Load more' })).toBeNull();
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
  const old = { ...createEvalApi('', vi.fn()), runs: vi.fn().mockImplementation(() => new Promise(r => { resolve = r; })) };
  const view = render(<History api={old} onOpen={vi.fn()} />);
  const fresh = { ...createEvalApi('', vi.fn()), runs: vi.fn().mockResolvedValue({ runs: [{ ...summary(), run_id: 'fresh' }], next_cursor: null }) };
  view.rerender(<History api={fresh} onOpen={vi.fn()} />); await screen.findByRole('link', { name: 'saved' });
  expect(old.runs.mock.calls[0][0].aborted).toBe(true);
  await act(async () => { resolve({ runs: [summary()], next_cursor: null }); }); expect(screen.getAllByRole('link', { name: 'saved' })).toHaveLength(1);
  expect(screen.getByRole('link', { name: 'saved' }).getAttribute('href')).toBe('/?run=fresh');
});
it('history formats the run date for the locale instead of showing raw ISO', async () => {
  const api = { ...createEvalApi('', vi.fn()), runs: vi.fn().mockResolvedValue({ runs: [summary()] }) };
  render(<History api={api} onOpen={vi.fn()} />);
  expect(await screen.findByText(new Date('2026-11-23T10:00:00Z').toLocaleString())).toBeTruthy();
  expect(screen.queryByText('2026-11-23T10:00:00Z')).toBeNull();
});

it('shows the engine version and short SHA with the full SHA in the tooltip', async () => {
 const sha = 'abcdef0123456789abcdef0123456789abcdef01';
 const runs = vi.fn().mockResolvedValue({ runs: [{ ...summary(), engine_git_sha: sha }] });
 renderHistory({ runs });
 const version = await screen.findByText('engine-v5');
 const cell = version.closest('td');
 expect(cell?.textContent).toContain('abcdef0');
 act(() => version.closest('button')?.focus());
 expect((await screen.findByRole('tooltip')).textContent).toBe(sha);
});

it('history searches the complete saved configuration across cursor pages without fetching details', async () => {
 const remote = { ...summary(), run_id: 'remote', name: 'Evening', description: 'Rare metadata', combo: { model: 'gemini', tier: 'pro', effort: 'high' }, combo_key: 'gemini/pro/high', eval_git_sha: 'different-eval-sha' };
 const api = { ...createEvalApi('', vi.fn()), runs: vi.fn().mockResolvedValueOnce({ runs: [summary()], next_cursor: 'tail' }).mockResolvedValueOnce({ runs: [remote] }), run: vi.fn() };
 render(<History api={api} onOpen={vi.fn()} />);
 await screen.findByRole('link', { name: 'saved' });
 fireEvent.change(screen.getByLabelText('Search history'), { target: { value: 'RARE METADATA' } });
 await screen.findByRole('button', { name: 'Actions for Evening' });
 expect(api.runs.mock.calls[1][1]).toBe('tail'); expect(api.run).not.toHaveBeenCalled();
 fireEvent.change(screen.getByLabelText('Search history'), { target: { value: 'different-eval-sha' } });
 expect(screen.getAllByRole('link', { name: 'saved' })).toHaveLength(1);
 fireEvent.change(screen.getByLabelText('Search history'), { target: { value: '' } });
 for (const name of ['Date', 'Dataset', 'Sessions', 'Evaluation type', 'Model / tier', 'Settings', 'Engine version', 'Status', 'Failures', 'Cost']) {
   if (name !== 'Date') expect(screen.getByLabelText(`Filter ${name}`)).toBeTruthy();
   const column = screen.getByRole('columnheader', { name });
   expect(within(column).queryByRole('button')).toBeNull();
   fireEvent.click(column);
   expect(column.getAttribute('aria-sort')).toBe('ascending');
   fireEvent.keyDown(column, { key: 'Enter' });
   expect(column.getAttribute('aria-sort')).toBe('descending');
 }
 fireEvent.change(screen.getByLabelText('Filter Model / tier'), { target: { value: 'claude' } });
 expect(screen.getAllByRole('link', { name: 'saved' })).toHaveLength(1);
 fireEvent.change(screen.getByLabelText('Date from'), { target: { value: '2026-11-24' } });
 expect(screen.queryAllByRole('link')).toHaveLength(0);
});
it('history uses native run links with ordinary-click SPA navigation', async () => {
 render(<History api={{ ...createEvalApi('', vi.fn()), runs: vi.fn().mockResolvedValue({ runs: [summary()] }) }} />);
 const link = await screen.findByRole('link', { name: 'saved' });
 expect(link.getAttribute('href')).toContain('?run=r1');
 fireEvent.click(link, { ctrlKey: true }); expect(currentLocation()).toBe('/');
 fireEvent.click(link); expect(currentLocation()).toBe('/?run=r1');
 expect(screen.queryByRole('columnheader', { name: 'ID' })).toBeNull();
});
it('detail names runs and labels unit configuration and repeated attempts in a compact table', async () => {
 const run = { ...detail(), name: 'Morning', combo: { model: 'claude', tier: 'sonnet', effort: 'high' }, combo_key: 'claude/sonnet/high', units: detail().units.map(unit => ({ ...unit, combo: { model: 'claude', tier: 'sonnet', effort: 'high' }, combo_key: 'claude/sonnet/high' })) };
 renderRunView({ saved: run });
 await screen.findByRole('heading', { name: 'Run - Morning' });
 const table = screen.getByRole('table');
 expect(table.textContent).toContain('sonnet'); expect(table.textContent).toContain('1 / 3'); expect(table.textContent).toContain('3 / 3');
 expect(screen.queryByText('Saved configuration and versions', { selector: 'summary' })).toBeNull();
});

it('a keyboard sort loads all history pages and orders cost numerically', async () => {
 const runs = vi.fn().mockResolvedValueOnce({ runs: [{ ...summary(), cost_usd_est: 10 }], next_cursor: 'p2' })
   .mockResolvedValueOnce({ runs: [{ ...summary(), run_id: 'r2', cost_usd_est: 2 }] });
 render(<History api={{ ...createEvalApi('', vi.fn()), runs }} />);
 const cost = await screen.findByRole('columnheader', { name: 'Cost' });
 fireEvent.keyDown(cost, { key: 'Enter' });
 await screen.findByText('All 2 saved runs searched.');
 const ordered = () => screen.getAllByRole('link', { name: 'saved' }).map(link => link.getAttribute('href'));
 expect(ordered()).toEqual(['/?run=r2', '/?run=r1']);
 fireEvent.keyDown(cost, { key: ' ' });
 expect(ordered()).toEqual(['/?run=r1', '/?run=r2']);
});
function renderHistory(api: Partial<EvalApi>) {
 return render(<History api={{ ...createEvalApi('', vi.fn()), ...api }} onOpen={vi.fn()} />);
}
it('automatically drains every history page for a filter and aborts the active page on unmount', async () => {
 let pageSignal: AbortSignal | undefined;
 const runs = vi.fn().mockResolvedValueOnce({ runs: [summary()], next_cursor: 'p2' })
   .mockResolvedValueOnce({ runs: [{ ...summary(), run_id: 'r2' }], next_cursor: 'p3' })
   .mockImplementationOnce((signal: AbortSignal) => { pageSignal = signal; return new Promise(() => {}); });
 const view = renderHistory({ runs });
 await screen.findByRole('link', { name: 'saved' });
 fireEvent.change(screen.getByLabelText('Filter Status'), { target: { value: 'DONE' } });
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
 await screen.findByRole('link', { name: 'saved' });
 fireEvent.change(screen.getByLabelText('Search history'), { target: { value: 'saved' } });
 expect((await screen.findByRole('alert')).textContent).toContain('Results are incomplete');
 expect(screen.getAllByRole('link', { name: 'saved' })).toHaveLength(1);
 fireEvent.click(screen.getByRole('button', { name: 'Retry history' }));
 await screen.findByText('All 2 saved runs searched.');
 expect(screen.getAllByRole('link', { name: 'saved' })).toHaveLength(2);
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
it('opens Details by keyboard at the existing run detail route', async () => {
 const onOpen = vi.fn();
 render(<History api={{ ...createEvalApi('', vi.fn()), runs: vi.fn().mockResolvedValue({ runs: [summary()] }) }} onOpen={onOpen} />);
 await openActions();
 const details = await screen.findByRole('menuitem', { name: 'Details' });
 details.focus();
 fireEvent.keyDown(details, { key: 'Enter' });
 expect(onOpen).toHaveBeenCalledExactlyOnceWith('r1');
});
it('filters by the same local calendar date shown for a run near midnight', async () => {
 // Run this test in America/Los_Angeles too: local late evening is the next UTC day.
 const created_at = new Date(2026, 10, 23, 23, 30).toISOString();
 render(<History api={{ ...createEvalApi('', vi.fn()), runs: vi.fn().mockResolvedValue({ runs: [{ ...summary(), created_at }] }) }} onOpen={vi.fn()} />);
 await screen.findByText(new Date(created_at).toLocaleString());
 fireEvent.change(screen.getByLabelText('Date from'), { target: { value: '2026-11-23' } });
 fireEvent.change(screen.getByLabelText('Date to'), { target: { value: '2026-11-23' } });
 expect(screen.getByRole('link', { name: 'saved' })).toBeTruthy();
 fireEvent.change(screen.getByLabelText('Date from'), { target: { value: '2026-11-24' } });
 expect(screen.queryByRole('link', { name: 'saved' })).toBeNull();
});
const openActions = async (name = 'saved') => {
 await screen.findByRole('link', { name });
 fireEvent.keyDown(screen.getByRole('button', { name: `Actions for ${name}` }), { key: 'Enter' });
};
it.each([false, undefined])('omits write actions without a true management capability (%s)', async can_manage => {
 const sources = ['running', 'done'].map(status => ({ ...summary(), status, can_manage }));
 const runs = vi.fn().mockResolvedValue({ runs: [sources[0]] });
 const view = renderHistory({ runs });
 await openActions();
 await screen.findByRole('menuitem', { name: 'Details' });
 expect(screen.queryByRole('menuitem', { name: 'Re-run' })).toBeNull();
 expect(screen.queryByRole('menuitem', { name: 'Cancel run' })).toBeNull();
 view.unmount();
 runs.mockResolvedValue({ runs: [sources[1]] });
 renderHistory({ runs });
 await openActions();
 await screen.findByRole('menuitem', { name: 'Details' });
 expect(screen.queryByRole('menuitem', { name: 'Delete' })).toBeNull();
});
it('shows Delete only for terminal runs', async () => {
 for (const [status, enabled] of [['done', true], ['partial', true], ['failed', true], ['cancelled', true], ['queued', false], ['running', false], ['deleting', false]] as const) {
  const runs = vi.fn().mockResolvedValue({ runs: [{ ...summary(), status }] });
  const view = renderHistory({ runs });
  await openActions();
  await screen.findByRole('menuitem', { name: 'Details' });
  expect(Boolean(screen.queryByRole('menuitem', { name: 'Delete' }))).toBe(enabled);
  view.unmount();
 }
});
it('Delete confirm states counts and what stays, posts the run id, then shows deleting', async () => {
 const deleteRun = vi.fn().mockResolvedValue({ run_id: 'r1', status: 'deleting' });
 renderHistory({ runs: vi.fn().mockResolvedValue({ runs: [summary()] }), deleteRun });
 await openActions();
 fireEvent.click(await screen.findByRole('menuitem', { name: 'Delete' }));
 const dialog = await screen.findByRole('alertdialog', { name: /Delete run/ });
 expect(dialog.textContent).toContain('4 units, 3 saved reports (each is one output file); datasets, gold and sessions stay');
 expect(deleteRun).not.toHaveBeenCalled();
 fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
 expect(deleteRun).not.toHaveBeenCalled();
 await openActions();
 fireEvent.click(await screen.findByRole('menuitem', { name: 'Delete' }));
 fireEvent.click(within(await screen.findByRole('alertdialog', { name: /Delete run/ })).getByRole('button', { name: 'Delete' }));
 await waitFor(() => expect(deleteRun).toHaveBeenCalledExactlyOnceWith('r1'));
 await waitFor(() => expect(screen.getByText('deleting')).toBeTruthy());
});
it('Delete shows a run_active refusal and keeps the row', async () => {
 const deleteRun = vi.fn().mockRejectedValue(new ApiError('Run is still active.', 409));
 renderHistory({ runs: vi.fn().mockResolvedValue({ runs: [summary()] }), deleteRun });
 await openActions();
 fireEvent.click(await screen.findByRole('menuitem', { name: 'Delete' }));
 fireEvent.click(within(await screen.findByRole('alertdialog', { name: /Delete run/ })).getByRole('button', { name: 'Delete' }));
 expect((await screen.findByRole('alert')).textContent).toContain('Run is still active.');
 expect(screen.getByText('done')).toBeTruthy();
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

it('selects up to four finished runs and lets Compare validate session identity', async () => {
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
 const api = { ...createEvalApi('', vi.fn()), runs: vi.fn().mockResolvedValue({ runs: rows }) };
 render(<History api={api} onOpen={vi.fn()} />);
 const select = (name: string) => screen.getByRole('checkbox', { name: `Select ${name}` });
 const compare = await screen.findByRole('button', { name: 'Compare' });
 expect((compare as HTMLButtonElement).disabled).toBe(true);
 for (const id of ['active', 'empty', 'failed']) expect(select(id).getAttribute('aria-disabled')).toBe('true');
 fireEvent.click(select('a'));
 expect(select('other').getAttribute('aria-disabled')).toBe('false');
 expect(select('other').getAttribute('title')).toBeNull();
 fireEvent.click(select('other'));
 expect(select('other').getAttribute('aria-checked')).toBe('true');
 expect(screen.getByText('2 selected')).toBeTruthy();
 for (const id of ['b', 'c']) fireEvent.click(select(id));
 expect(select('e').getAttribute('aria-disabled')).toBe('true');
 fireEvent.click(select('e'));
 expect(select('e').getAttribute('aria-checked')).toBe('false');
 expect(screen.getByText('4 selected')).toBeTruthy();
 fireEvent.click(select('c'));
 expect(select('e').getAttribute('aria-disabled')).not.toBe('true');
 fireEvent.click(select('e'));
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
 const api = { ...createEvalApi('', vi.fn()), runs: vi.fn().mockResolvedValue({ runs: [{ ...summary(), status, done_units }] }) };
 render(<History api={api} onOpen={vi.fn()} />);
 const link = await screen.findByRole('link', { name: 'Open' });
 const params = new URL(link.getAttribute('href')!, 'http://eval.test').searchParams;
 expect(params.get(compare ? 'runs' : 'run')).toBe('r1');
 expect(params.get('view')).toBe(compare ? 'compare' : null);
 expect(params.has(compare ? 'run' : 'runs')).toBe(false);
 expect(params.has('launch')).toBe(false);
});

it('keeps history usable when the task catalog is missing', async () => {
  let finishCatalog!: (result: object) => void;
  const catalog = new Promise<object>(resolve => { finishCatalog = resolve; });
  const options = vi.fn().mockReturnValue(catalog);
  const runs = vi.fn().mockResolvedValue({ runs: [summary()] });
  render(<History api={{ ...createEvalApi('', vi.fn()), runs, options }} />);
  await waitFor(() => expect(options).toHaveBeenCalledOnce());
  await act(async () => { finishCatalog({}); });
  expect(screen.getByText('coding')).toBeTruthy();
  expect(screen.getByRole('link', { name: 'Open' })).toBeTruthy();
});

it('retries a history failure and shows runs even when the options catalog is unavailable', async () => {
  const runs = vi.fn().mockRejectedValueOnce(new Error('History unavailable')).mockResolvedValue({ runs: [summary()] });
  const options = vi.fn().mockRejectedValue(new Error('Options unavailable'));
  render(<History api={{ ...createEvalApi('', vi.fn()), runs, options }} />);
  expect(await screen.findByText('History unavailable')).toBeTruthy();
  expect(options).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: 'Retry history' }));
  expect(await screen.findByRole('link', { name: 'saved' })).toBeTruthy();
  expect(runs).toHaveBeenCalledTimes(2);
  expect(screen.getByText('coding')).toBeTruthy();
  expect(screen.queryByRole('alert')).toBeNull();
});

it('uses catalog task labels in History badges and filters', async () => {
  const runs = [
    { ...summary(), run_id: 'c1' },
    { ...summary(), run_id: 'd1', task: 'clinician_detection' as const, engine: 'clinician-detect' },
  ];
  const options = vi.fn().mockResolvedValue({ tasks: [
    { id: 'coding', label: 'MITI coding' },
    { id: 'clinician_detection', label: 'Speaker detection' },
  ] });
  const api = { ...createEvalApi('', vi.fn()), runs: vi.fn().mockResolvedValue({ runs }), options };
  render(<History api={api} />);
  expect(await screen.findByText('Speaker detection')).toBeTruthy();
  expect(screen.getByText('MITI coding')).toBeTruthy();
  fireEvent.change(screen.getByLabelText('Filter Evaluation type'), { target: { value: 'Speaker detection' } });
  expect(screen.queryByText('MITI coding')).toBeNull();
  expect(screen.getByText('Speaker detection')).toBeTruthy();
});

it('opens and selects terminal detection failures while active detection stays in Run', async () => {
  const detection = { ...summary(), task: 'clinician_detection' as const, engine: 'clinician-detect', done_units: 0, failed_units: 1 };
  const failed = { ...detection, run_id: 'failed-detection', name: 'Failed detection', status: 'failed' as const };
  const running = { ...detection, run_id: 'active-detection', name: 'Active detection', status: 'running' as const };
  const api = { ...createEvalApi('', vi.fn()), runs: vi.fn().mockResolvedValue({ runs: [failed, running] }), options: vi.fn().mockResolvedValue({ tasks: [] }) };
  render(<History api={api} />);
  const failedSelect = await screen.findByRole('checkbox', { name: 'Select Failed detection' });
  const activeSelect = screen.getByRole('checkbox', { name: 'Select Active detection' });
  const target = (row: HTMLElement) => within(row.closest('tr')!).getByRole('link', { name: 'Open' }).getAttribute('href');
  expect(target(failedSelect)).toContain('view=compare');
  expect(target(activeSelect)).toContain('run=active-detection');
  expect(activeSelect.getAttribute('aria-disabled')).toBe('true');
  fireEvent.click(failedSelect);
  fireEvent.click(screen.getByRole('button', { name: 'Compare' }));
  expect(currentLocation()).toContain('runs=failed-detection');
});
