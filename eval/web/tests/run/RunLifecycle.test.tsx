// @vitest-environment jsdom
import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { render } from 'tests/helpers/testRender';
import { optionsFixture } from 'tests/helpers/testOptions';
import { afterEach, expect, it, vi } from 'vitest';
import { History } from '@/history/History';
import { RunView } from '@/run/RunView';
import { ApiError, createEvalApi, type RunDetail, type RunStatus } from '@/api';
afterEach(() => { cleanup(); vi.useRealTimers(); });
const run = (status: RunStatus = 'running'): RunDetail => ({ can_manage: true, error_code: null, run_id: 'r1', name: 'Morning', status, created_at: '2026-11-23T10:00:00Z', input: { dataset_id: 'saved', session_ids: ['s1'] }, launch_id: 'launch', task: 'coding', engine: 'miti', combo: { model: 'claude', tier: 'sonnet', effort: 'low' }, combo_key: 'claude/sonnet/low', session_count: 1, session_set_hash: 'hash', repeats: 1, total_units: 7, completed_units: 4, done_units: 3, failed_units: 1, cancelled_units: 0, usage: { input_tokens: 0, output_tokens: 0 }, cost_usd_est: null, unpriced_units: 0, engine_version: 5, engine_git_sha: 'test-sha', eval_git_sha: 'eval-sha', units: [] });
const apiFor = (value = run()) => ({ ...createEvalApi('', vi.fn()), options: vi.fn().mockResolvedValue(optionsFixture()), run: vi.fn().mockResolvedValue(value), runs: vi.fn().mockResolvedValue({ runs: [value] }), cancel: vi.fn().mockResolvedValue({ run_id: 'r1', status: 'running' }) });
async function openCancel() {
 const button = await screen.findByRole('button', { name: 'Cancel run' }); button.focus(); fireEvent.click(button); return button;
}
it('detail confirms cancellation with dialog focus and returns focus after Escape without a POST', async () => {
 const api = apiFor(); render(<RunView api={api} runId="r1" />);
 const trigger = await openCancel(); const dialog = await screen.findByRole('alertdialog', { name: 'Stop this eval run?' });
 expect(dialog.textContent).toContain('Runs already finished are kept and can be compared. Runs already in progress will finish; no new runs start.');
 await waitFor(() => expect(dialog.contains(document.activeElement)).toBe(true));
 const close = within(dialog).getByRole('button', { name: 'Keep running' }); close.focus(); fireEvent.keyDown(close, { key: 'Tab' }); expect(dialog.contains(document.activeElement)).toBe(true);
 fireEvent.keyDown(document.activeElement!, { key: 'Escape' }); await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull()); await waitFor(() => expect(document.activeElement).toBe(trigger)); expect(api.cancel).not.toHaveBeenCalled();
});
it.each(['queued', 'running', 'done', 'partial', 'failed', 'cancelled', 'deleting'] as const)('offers cancel only on active %s runs', async status => {
 const api = apiFor(run(status)); const view = render(<RunView api={api} runId="r1" />); await act(async () => {});
 expect(Boolean(screen.queryByRole('button', { name: 'Cancel run' }))).toBe(['queued', 'running'].includes(status)); view.unmount();
});
it('detail guards duplicate cancel clicks, shows pending copy and clears it when terminal', async () => {
 let resolve!: (value: { run_id: string; status: string }) => void;
 vi.useFakeTimers({ shouldAdvanceTime: true }); // real-time ticking for waitFor; the 3 s poll is advanced by hand
 const api = apiFor(); api.cancel.mockImplementation(() => new Promise(r => { resolve = r; }));
 render(<RunView api={api} runId="r1" />); await openCancel();
 const confirm = within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Cancel run' }); fireEvent.click(confirm); expect(confirm.getAttribute('aria-busy')).toBe('true'); fireEvent.click(confirm); expect(api.cancel).toHaveBeenCalledExactlyOnceWith('r1');
 await act(async () => { resolve({ run_id: 'r1', status: 'running' }); });
 expect(screen.getByText('Cancelled — runs already in progress will finish; no new runs start.')).toBeTruthy(); expect(screen.getByText('3/7')).toBeTruthy();
 api.run.mockResolvedValue(run('done')); await act(async () => { await vi.advanceTimersByTimeAsync(3000); }); await waitFor(() => expect(screen.queryByText('Cancelled — runs already in progress will finish; no new runs start.')).toBeNull());
});
it('detail retries cancellation errors and handles 409 with a fresh read', async () => {
 const api = apiFor(); api.cancel.mockRejectedValueOnce(new Error('offline')).mockRejectedValueOnce(new ApiError('Already finished', 409));
 render(<RunView api={api} runId="r1" />); await openCancel();
 const dialog = within(await screen.findByRole('alertdialog'));
 const confirm = dialog.getByRole('button', { name: 'Cancel run' });
 fireEvent.click(confirm);
 expect((await dialog.findByRole('alert')).textContent).toContain('offline');
 expect(dialog.getByRole('button', { name: 'Retry cancellation' })).toBe(confirm);
 api.run.mockResolvedValue(run('done'));
 fireEvent.click(confirm);
 expect(confirm.getAttribute('aria-busy')).toBe('true');
 await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
 expect(screen.queryByRole('alert')).toBeNull();
 expect(screen.queryByText(/cancelling/)).toBeNull();
 expect(screen.getByText('Done')).toBeTruthy();
 expect(api.cancel).toHaveBeenCalledTimes(2);
});
it('history refreshes active rows through GETs every 3 seconds then stops', async () => {
 vi.useFakeTimers();
 const fetcher = vi.fn<typeof fetch>(async input => {
  const request = input as Request;
  switch (new URL(request.url).pathname) {
   case '/v1/runs': return Response.json({ runs: [run()] });
   case '/v1/options': return Response.json(optionsFixture());
   case '/v1/runs/r1': return Response.json(run('done'));
   default: return new Response(null, { status: 404 });
  }
 });
 const refresh = () => fetcher.mock.calls.filter(([request]) => new URL((request as Request).url).pathname === '/v1/runs/r1');
 const view = render(<History api={createEvalApi('', fetcher)} onOpen={vi.fn()} />);
 await act(async () => {});
 expect(refresh()).toHaveLength(0);
 await act(async () => { await vi.advanceTimersByTimeAsync(2999); });
 expect(refresh()).toHaveLength(0);
 await act(async () => { await vi.advanceTimersByTimeAsync(1); });
 expect(refresh()).toHaveLength(1);
 expect(screen.getByText('done')).toBeTruthy();
 await act(async () => { await vi.advanceTimersByTimeAsync(9000); });
 expect(refresh()).toHaveLength(1);
 expect(fetcher.mock.calls.every(([request]) => (request as Request).method === 'GET')).toBe(true);
 view.unmount();
});
it('shows progress for a requested cancellation and aborts an in-flight history refresh', async () => {
 vi.useFakeTimers(); const api = apiFor({ ...run(), cancel_requested: true }); api.run.mockImplementation(() => new Promise(() => {})); const view = render(<History api={api} onOpen={vi.fn()} />); await act(async () => {});
 expect(screen.getByText('3/7')).toBeTruthy();
 expect(screen.getByText('Cancelled — runs already in progress will finish; no new runs start.')).toBeTruthy();
 await act(async () => { await vi.advanceTimersByTimeAsync(3000); }); const signal = api.run.mock.calls[0][1] as AbortSignal; view.unmount(); expect(signal.aborted).toBe(true);
});
it('uses one cancel POST for duplicate confirm clicks and accepts a terminal no-op response', async () => {
 const fetcher = vi.fn().mockImplementation((request: Request) => Promise.resolve(new Response(JSON.stringify(request.method === 'POST' ? { run_id: 'r1', status: 'done' } : fetcher.mock.calls.length === 1 ? run() : run('done')))));
 render(<RunView api={createEvalApi('', fetcher)} runId="r1" />); await openCancel();
 const confirm = within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Cancel run' }); fireEvent.click(confirm); fireEvent.click(confirm);
 await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
 const posts = fetcher.mock.calls.filter(call => call[0].method === 'POST'); expect(posts).toHaveLength(1); expect(new URL(posts[0][0].url).pathname).toBe('/v1/runs/r1/cancel'); expect(screen.getByText('Done')).toBeTruthy(); expect(screen.queryByRole('alert')).toBeNull();
});


it('keeps the run status retry busy until the read settles', async () => {
 const api = apiFor();
 let receive!: (value: RunDetail) => void;
 api.run.mockRejectedValueOnce(new Error('offline')).mockImplementation(() => new Promise(resolve => { receive = resolve; }));
 render(<RunView api={api} runId="r1" />);
 const retry = await screen.findByRole('button', { name: 'Retry run status' });
 fireEvent.click(retry);
 await waitFor(() => expect(retry.getAttribute('aria-busy')).toBe('true'));
 await act(async () => { receive(run('done')); });
 expect(screen.queryByRole('button', { name: 'Retry run status' })).toBeNull();
 expect(screen.getByText('Done')).toBeTruthy();
});

it('shows a busy rerun button until the newly created run opens', async () => {
 const open = vi.fn();
 let receive!: (value: { run_id: string }) => void;
 const api = { ...apiFor(run('done')), rerun: vi.fn().mockImplementation(() => new Promise(resolve => { receive = resolve; })) };
 render(<RunView api={api} runId="r1" onOpen={open} />);
 const rerun = await screen.findByRole('button', { name: 'Rerun…' });
 fireEvent.click(rerun);
 expect(rerun.getAttribute('aria-busy')).toBe('true');
 fireEvent.click(rerun);
 expect(api.rerun).toHaveBeenCalledOnce();
 await act(async () => { receive({ run_id: 'new-run' }); });
 expect(open).toHaveBeenCalledExactlyOnceWith('new-run');
 expect(rerun.getAttribute('aria-busy')).toBeNull();
});
