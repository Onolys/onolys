// @vitest-environment jsdom
import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { currentLocation, render } from 'tests/helpers/testRender';
import { afterEach, expect, it, vi } from 'vitest';
import { History } from '@/history/History';
import { RunView } from '@/run/RunView';
import { DELETE_OBSERVATION_MS, POLL_MS } from '@/constants';
import { ApiError, createEvalApi, type EvalApi, type RunDetail, type RunSummary } from '@/api';

afterEach(() => { cleanup(); vi.useRealTimers(); });
const missing = () => new ApiError('Run not found', 404);
const combo = { model: 'claude', tier: 'sonnet', effort: 'low' };
const run = (id: string, patch: Partial<RunSummary> = {}): RunSummary => ({ can_manage: true, error_code: null, run_id: id, name: id, status: 'done', created_at: '2026-11-23T10:00:00Z', input: { dataset_id: 'saved', session_ids: ['s1'] }, launch_id: 'launch', task: 'coding', engine: 'miti', combo, combo_key: 'claude/sonnet/low', session_count: 1, session_set_hash: 'hash', repeats: 3, total_units: 4, completed_units: 4, done_units: 3, failed_units: 1, cancelled_units: 0, usage: { input_tokens: 10, output_tokens: 4 }, cost_usd_est: .012, unpriced_units: 1, engine_version: 5, engine_git_sha: 'abc123', eval_git_sha: 'eval-sha', ...patch });
const detail = (patch: Partial<RunDetail> = {}): RunDetail => ({ ...run('r1'), units: [], ...patch });

/** Render History with the given rows and a deleteRun mock that succeeds unless overridden. */
function renderHistory(rows: RunSummary[], deleteRun: EvalApi['deleteRun'] = vi.fn().mockResolvedValue({ run_id: 'x', status: 'deleting' })) {
  const runs = vi.fn().mockResolvedValue({ runs: rows });
  const api = { ...createEvalApi('', vi.fn()), runs, run: vi.fn().mockRejectedValue(missing()), deleteRun };
  render(<History api={api} onOpen={vi.fn()} />);
  return { api, runs, deleteRun };
}
const select = (name: string) => screen.getByRole('checkbox', { name: `Select ${name}` });
const button = (name: string) => screen.getByRole('button', { name }) as HTMLButtonElement;
const dialog = () => screen.getByRole('alertdialog');

/** Clear the default ownership filter so shared runs are available in these cases. */
function showEveryone() {
  fireEvent.click(button('Filters'));
  fireEvent.keyDown(button('User 1'), { key: 'Enter' });
  fireEvent.click(screen.getByRole('menuitemcheckbox', { name: 'My runs' }));
  fireEvent.keyDown(screen.getByRole('menu'), { key: 'Escape' });
}


it('disables Delete and Compare while nothing is selected', async () => {
  renderHistory([run('a')]);
  await screen.findByRole('checkbox', { name: 'Select a' });
  expect(button('Delete').disabled).toBe(true);
  expect(screen.queryByText('Select runs to delete')).toBeNull();
  expect(screen.queryByText('Select runs to compare')).toBeNull();
  expect(button('Compare').disabled).toBe(true);
});
it('offers Delete in the owner menu and returns focus there after cancelling', async () => {
  const { deleteRun } = renderHistory([run('mine'), run('shared', { can_manage: false })]);
  const ownerActions = await screen.findByRole('button', { name: 'Actions for mine' });
  showEveryone();
  fireEvent.keyDown(button('Actions for shared'), { key: 'Enter' });
  expect(screen.getAllByRole('menuitem').map(item => item.textContent)).toEqual(['Open run', 'Compare']);
  fireEvent.keyDown(screen.getByRole('menu'), { key: 'Escape' });
  fireEvent.keyDown(ownerActions, { key: 'Enter' });
  fireEvent.click(screen.getByRole('menuitem', { name: 'Delete' }));
  const confirmation = await screen.findByRole('alertdialog');
  expect(confirmation.textContent).toContain('mine');
  fireEvent.click(within(confirmation).getByRole('button', { name: 'Cancel' }));
  await waitFor(() => expect(document.activeElement).toBe(ownerActions));
  expect(deleteRun).not.toHaveBeenCalled();
  expect(screen.getByText('0 selected')).toBeTruthy();
});
it('lets users select a run they cannot compare when they can delete it, and keeps Compare disabled with the reason', async () => {
  renderHistory([run('a'), run('empty', { done_units: 0, failed_units: 4, status: 'failed' })]);
  await screen.findByRole('checkbox', { name: 'Select a' });
  expect(select('empty').getAttribute('aria-disabled')).toBe('false');
  fireEvent.click(select('a')); fireEvent.click(select('empty'));
  expect(button('Compare').disabled).toBe(true);
  expect(button('Compare').getAttribute('aria-describedby')).toBe(screen.getByText('Some selected runs have no finished results').id);
  expect(button('Delete').disabled).toBe(false);
  fireEvent.click(select('empty'));
  expect(button('Compare').disabled).toBe(false);
  expect(button('Compare').title).toBe('');
  expect(screen.queryByText('Some selected runs have no finished results')).toBeNull();
});
it('keeps Delete disabled when a selected run is not owned, but still lets it be compared', async () => {
  renderHistory([run('mine'), run('shared', { can_manage: false })]);
  await screen.findByRole('checkbox', { name: 'Select mine' });
  showEveryone();
  fireEvent.click(select('mine')); fireEvent.click(select('shared'));
  expect(button('Compare').disabled).toBe(false);
  expect(button('Delete').disabled).toBe(true);
  expect(button('Delete').title).toBe('Only your finished runs can be deleted');
  fireEvent.click(select('shared'));
  expect(button('Delete').disabled).toBe(false);
});
it('does not offer selection for runs that are neither comparable nor deletable', async () => {
  renderHistory([run('active', { status: 'running' }), run('theirs', { can_manage: false, status: 'failed', done_units: 0 })]);
  await screen.findByRole('checkbox', { name: 'Select active' });
  showEveryone();
  expect(select('active').getAttribute('aria-disabled')).toBe('true');
  expect(select('theirs').getAttribute('aria-disabled')).toBe('true');
});
it('selects more than four runs for Delete while Compare is limited to four', async () => {
  renderHistory(['a', 'b', 'c', 'd', 'e'].map(id => run(id)));
  await screen.findByRole('checkbox', { name: 'Select a' });
  for (const id of ['a', 'b', 'c', 'd']) fireEvent.click(select(id));
  expect(button('Compare').disabled).toBe(false);
  fireEvent.click(select('e'));
  expect(screen.getByText('5 selected')).toBeTruthy();
  expect(button('Compare').disabled).toBe(true);
  expect(button('Compare').title).toBe('Compare up to 4 runs');
  expect(button('Delete').disabled).toBe(false);
  fireEvent.click(select('e'));
  expect(button('Compare').disabled).toBe(false);
});
it('cancelling the confirmation deletes nothing and keeps the selection', async () => {
  const { deleteRun } = renderHistory([run('a'), run('b')]);
  await screen.findByRole('checkbox', { name: 'Select a' });
  fireEvent.click(select('a')); fireEvent.click(select('b'));
  fireEvent.click(button('Delete'));
  expect(within(dialog()).getByText('Delete 2 runs?')).toBeTruthy();
  fireEvent.click(within(dialog()).getByRole('button', { name: 'Cancel' }));
  await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
  expect(deleteRun).not.toHaveBeenCalled();
  expect(screen.getByText('2 selected')).toBeTruthy();
});
it('confirming deletes every selected run, refreshes the list and clears the selection', async () => {
  const { deleteRun, runs } = renderHistory([run('a'), run('b'), run('c')]);
  await screen.findByRole('checkbox', { name: 'Select a' });
  runs.mockResolvedValue({ runs: [run('b')] });
  fireEvent.click(select('a')); fireEvent.click(select('c'));
  fireEvent.click(button('Delete'));
  fireEvent.click(within(dialog()).getByRole('button', { name: 'Delete' }));
  await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
  expect(deleteRun).toHaveBeenCalledTimes(2);
  expect(deleteRun).toHaveBeenCalledWith('a', expect.anything());
  expect(deleteRun).toHaveBeenCalledWith('c', expect.anything());
  expect(screen.getByText('0 selected')).toBeTruthy();
  await waitFor(() => expect(runs).toHaveBeenCalledTimes(2));
});
it('removes a confirmed deletion from History when the directory refresh fails', async () => {
  const { runs } = renderHistory([run('a'), run('b')]);
  await screen.findByRole('checkbox', { name: 'Select a' });
  runs.mockRejectedValue(new Error('History unavailable'));
  fireEvent.click(select('a'));
  fireEvent.click(button('Delete'));
  fireEvent.click(within(dialog()).getByRole('button', { name: 'Delete' }));
  expect((await screen.findByRole('alert')).textContent).toContain('History unavailable');
  expect(screen.queryByRole('checkbox', { name: 'Select a' })).toBeNull();
  expect(select('b')).toBeTruthy();
});
it('can deselect a run that starts deleting while selected', async () => {
  vi.useFakeTimers();
  const deleting = { status: 'deleting' } as const;
  const { runs } = renderHistory([run('a'), run('b'), run('c', deleting)]);
  await act(async () => {});
  fireEvent.click(select('a'));
  fireEvent.click(select('b'));
  runs.mockResolvedValue({ runs: [run('a', deleting), run('b'), run('c', deleting)] });
  await act(async () => { await vi.advanceTimersByTimeAsync(POLL_MS); });
  expect(button('Delete').disabled).toBe(true);
  expect(select('a').getAttribute('aria-disabled')).toBe('false');
  fireEvent.click(select('a'));
  expect(select('a').getAttribute('aria-disabled')).toBe('true');
  fireEvent.click(select('a'));
  expect(screen.getByText('1 selected')).toBeTruthy();
  expect(button('Delete').disabled).toBe(false);
  expect(button('Compare').disabled).toBe(false);
});
it('reports a partial failure, keeps the failed runs in the dialog and retries only them', async () => {
  const deleteRun = vi.fn().mockImplementation(async (id: string) => {
    if (id === 'b') throw new ApiError('Run is busy', 409);
    return { run_id: id, status: 'deleting' };
  });
  const { runs } = renderHistory([run('a'), run('b')], deleteRun);
  await screen.findByRole('checkbox', { name: 'Select a' });
  fireEvent.click(select('a')); fireEvent.click(select('b'));
  fireEvent.click(button('Delete'));
  fireEvent.click(within(dialog()).getByRole('button', { name: 'Delete' }));
  const alert = await within(dialog()).findByRole('alert');
  expect(alert.textContent).toContain('Deleted 1 of 2');
  expect(alert.textContent).toContain('b: Run is busy');
  expect(deleteRun).toHaveBeenCalledTimes(2);
  await waitFor(() => expect(runs).toHaveBeenCalledTimes(2));
  expect(within(dialog()).getByText('Delete run b?')).toBeTruthy();
  deleteRun.mockResolvedValue({ run_id: 'b', status: 'deleting' });
  fireEvent.click(within(dialog()).getByRole('button', { name: 'Retry delete' }));
  await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
  expect(deleteRun).toHaveBeenCalledTimes(3);
  expect(deleteRun).toHaveBeenLastCalledWith('b', expect.anything());
});

/** Render the run page for one run with a deleteRun mock. */
function renderRunPage(saved: RunDetail, deleteRun: EvalApi['deleteRun'] = vi.fn().mockResolvedValue({ run_id: saved.run_id, status: 'deleting' })) {
  const api = { ...createEvalApi('', vi.fn()), run: vi.fn().mockResolvedValue(saved), deleteRun };
  const view = render(<RunView api={api} runId={saved.run_id} />, { route: '/?view=run&run=r1' });
  return { api, deleteRun, view };
}
it('run page: Delete is hidden for runs the user may not delete', async () => {
  renderRunPage(detail({ can_manage: false }));
  await screen.findByRole('heading', { name: 'Run - r1' });
  expect(screen.queryByRole('button', { name: 'Delete' })).toBeNull();
  cleanup();
  renderRunPage(detail({ status: 'running' }));
  await screen.findByRole('heading', { name: 'Run - r1' });
  expect(screen.queryByRole('button', { name: 'Delete' })).toBeNull();
});
it('run page: cancelling the confirmation deletes nothing', async () => {
  const { deleteRun } = renderRunPage(detail());
  fireEvent.click(await screen.findByRole('button', { name: 'Delete' }));
  expect(within(dialog()).getByText('Delete run r1?')).toBeTruthy();
  fireEvent.click(within(dialog()).getByRole('button', { name: 'Cancel' }));
  await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
  expect(deleteRun).not.toHaveBeenCalled();
  expect(currentLocation()).toBe('/?view=run&run=r1');
});
it('run page stays busy after acceptance and returns to History only after a 404', async () => {
  vi.useFakeTimers();
  const { api, deleteRun } = renderRunPage(detail());
  await act(async () => {});
  fireEvent.click(button('Delete'));
  api.run.mockResolvedValue(detail({ status: 'deleting' }));
  const confirm = within(dialog()).getByRole('button', { name: 'Delete' });
  fireEvent.click(confirm);
  fireEvent.click(confirm);
  await act(async () => {});
  expect(confirm.getAttribute('aria-busy')).toBe('true');
  expect((confirm as HTMLButtonElement).disabled).toBe(true);
  expect(currentLocation()).toBe('/?view=run&run=r1');
  expect(deleteRun).toHaveBeenCalledExactlyOnceWith('r1', expect.anything());
  api.run.mockRejectedValue(missing());
  await act(async () => { await vi.advanceTimersByTimeAsync(POLL_MS); });
  expect(currentLocation()).toBe('/?view=history');
});

it('run page: a failed delete shows the error and stays on the run', async () => {
  const { deleteRun } = renderRunPage(detail(), vi.fn().mockRejectedValue(new ApiError('Run is busy', 409)));
  fireEvent.click(await screen.findByRole('button', { name: 'Delete' }));
  fireEvent.click(within(dialog()).getByRole('button', { name: 'Delete' }));
  expect((await within(dialog()).findByRole('alert')).textContent).toContain('Run is busy');
  expect(deleteRun).toHaveBeenCalledTimes(1);
  expect(currentLocation()).toBe('/?view=run&run=r1');
});

it('shows terminal deletion failure and lets the owner retry it', async () => {
  const { api, deleteRun } = renderRunPage(detail());
  fireEvent.click(await screen.findByRole('button', { name: 'Delete' }));
  api.run.mockResolvedValue(detail({ status: 'deleting', delete_error: 'internal_error' }));
  fireEvent.click(within(dialog()).getByRole('button', { name: 'Delete' }));
  expect((await within(dialog()).findByRole('alert')).textContent).toContain('Deletion failed');
  expect(currentLocation()).toBe('/?view=run&run=r1');
  fireEvent.click(within(dialog()).getByRole('button', { name: 'Close' }));
  await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
  expect(await screen.findByRole('button', { name: 'Retry delete' })).toBeTruthy();
  expect(deleteRun).toHaveBeenCalledTimes(1);
});

it('offers a status check without another POST when deletion outlasts observation', async () => {
  vi.useFakeTimers();
  const { api, deleteRun } = renderRunPage(detail());
  await act(async () => {});
  fireEvent.click(button('Delete'));
  api.run.mockResolvedValue(detail({ status: 'deleting' }));
  fireEvent.click(within(dialog()).getByRole('button', { name: 'Delete' }));
  await act(async () => { await vi.advanceTimersByTimeAsync(DELETE_OBSERVATION_MS); });
  const alert = within(dialog()).getByRole('alert');
  expect(alert.textContent).toContain('still processing');
  expect(alert.textContent).not.toContain('Deleted');
  api.run.mockRejectedValue(missing());
  fireEvent.click(within(dialog()).getByRole('button', { name: 'Check status' }));
  await act(async () => {});
  expect(deleteRun).toHaveBeenCalledTimes(1);
  expect(currentLocation()).toBe('/?view=history');
});


it('aborts an in-progress deletion check when the run view unmounts', async () => {
  const { api, view } = renderRunPage(detail());
  fireEvent.click(await screen.findByRole('button', { name: 'Delete' }));
  let signal: AbortSignal | undefined;
  api.run.mockImplementation((_id, supplied: AbortSignal) => {
    signal = supplied;
    return new Promise(() => {});
  });
  fireEvent.click(within(dialog()).getByRole('button', { name: 'Delete' }));
  await waitFor(() => expect(signal?.aborted).toBe(false));
  view.unmount();
  expect(signal?.aborted).toBe(true);
});
