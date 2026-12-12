// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import type { AuthUser } from '@ds/auth';
import { afterEach, expect, it, vi } from 'vitest';
import { Root } from '@/Root';
import { signedInService, signedOutService } from 'tests/helpers/testAuth';
import { optionsFixture } from 'tests/helpers/testOptions';

/** The shared replay hands the base fetch a Request, not a URL string. */
const reqUrl = (input: RequestInfo | URL) => (input instanceof Request ? input.url : String(input));

afterEach(() => { cleanup(); window.history.replaceState({}, '', '/'); });
it.each(['/', '/?runs=r1&view=compare&tab=overview'])('never calls the API while signed out at %s', async path => {
  window.history.replaceState({}, '', path);
  const baseFetch = vi.fn();
  render(<Root service={signedOutService()} baseFetch={baseFetch} />);
  await screen.findByRole('button', { name: 'Log in' }); expect(baseFetch).not.toHaveBeenCalled();
});
it('checks allowlist before loading the new run screen', async () => {
  const baseFetch = vi.fn().mockResolvedValue(new Response('{}', { status: 403 }));
  render(<Root service={await signedInService()} baseFetch={baseFetch} />);
  expect(await screen.findByText('No access')).toBeTruthy();
  expect(screen.queryByRole('heading', { name: 'New run' })).toBeNull(); expect(baseFetch).toHaveBeenCalledTimes(1);
});
it('a repeated 401 offers sign-in recovery after exactly one token refresh', async () => {
  const provider = await signedInService();
  const baseFetch = vi.fn().mockResolvedValue(new Response('{}', { status: 401 }));
  const getToken = vi.spyOn(provider, 'getToken');
  const signOut = vi.spyOn(provider, 'signOut');
  render(<Root service={provider} baseFetch={baseFetch} />);
  await screen.findByRole('heading', { name: 'Session expired' });
  expect(baseFetch).toHaveBeenCalledTimes(2);
  expect(getToken.mock.calls.filter(([force]) => force === true)).toHaveLength(1);
  expect(signOut).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: 'Sign out' }));
  await screen.findByRole('button', { name: 'Log in' });
  expect(signOut).toHaveBeenCalledOnce();
});
it('loads New run only after an allowed /me response', async () => {
  const baseFetch = vi.fn(async (input: RequestInfo | URL) => new Response(JSON.stringify(reqUrl(input).endsWith('/me') ? {} : reqUrl(input).includes('/options') ? optionsFixture() : { datasets: [], errors: [] })));
  render(<Root service={await signedInService()} baseFetch={baseFetch} />);
  expect(await screen.findByRole('heading', { name: 'New run' })).toBeTruthy();
  await waitFor(() => expect(baseFetch.mock.calls.length).toBe(3));
  expect(reqUrl(baseFetch.mock.calls[0][0])).toContain('/v1/me');
});
it('clears the previous user view and checks access again when the UID changes', async () => {
  const account = (uid: string): AuthUser => ({
    uid, email: 'allowed@example.test', emailVerified: true, displayName: null,
  });
  const service = signedOutService();
  let report = (_user: AuthUser | null) => {};
  vi.spyOn(service, 'onAuthStateChanged').mockImplementation(callback => {
    report = callback;
    callback(account('first'));
    return () => {};
  });
  vi.spyOn(service, 'getToken').mockResolvedValue('synthetic');
  let gateChecks = 0;
  const baseFetch = vi.fn(async (input: RequestInfo | URL) => {
    const path = new URL(reqUrl(input), window.location.href).pathname;
    if (path === '/v1/me') {
      gateChecks += 1;
      return new Response('{}', { status: gateChecks === 1 ? 200 : 403 });
    }
    if (path === '/v1/options') return Response.json(optionsFixture());
    if (path !== '/v1/runs') return new Response(null, { status: 404 });
    return Response.json({
      runs: [{ run_id: 'private-run', can_manage: true, name: 'Private run', input: { upload_id: 'private-upload' },
        status: 'queued', created_at: '2026-01-01T00:00:00Z', session_count: 1, repeats: 1,
        task: 'coding', engine: 'miti', combo: { model: 'test', tier: 'test', effort: 'low' }, total_units: 1,
        failed_units: 0, done_units: 0, usage: { calls: 0 }, cost_usd_est: 0,
        engine_version: 1, engine_git_sha: 'test-sha' }],
    });
  });
  window.history.replaceState({}, '', '/?view=history');
  render(<Root service={service} baseFetch={baseFetch} />);
  await screen.findByRole('checkbox', { name: 'Select Private run' });
  act(() => report(account('second')));
  expect(await screen.findByText('No access')).toBeTruthy();
  expect(screen.queryByRole('checkbox', { name: 'Select Private run' })).toBeNull();
  expect(gateChecks).toBe(2);
});

it('a request from the previous identity cannot retry with the next account token', async () => {
  const service = signedOutService();
  let activeUid = 'first';
  vi.spyOn(service, 'onAuthStateChanged').mockImplementation(callback => {
    callback({ uid: activeUid, email: 'allowed@example.test', emailVerified: true, displayName: null });
    return () => {};
  });
  const getToken = vi.spyOn(service, 'getToken').mockImplementation(async (_force, expected) =>
    expected === undefined || expected === activeUid ? activeUid : null,
  );
  const signOut = vi.spyOn(service, 'signOut');
  let respond!: (result: Response) => void;
  const delayed = new Promise<Response>(resolve => { respond = resolve; });
  const baseFetch = vi.fn().mockReturnValue(delayed);
  render(<Root service={service} baseFetch={baseFetch} />);
  await waitFor(() => expect(baseFetch).toHaveBeenCalledOnce());
  // Firebase switches accounts before React receives the new auth state.
  activeUid = 'second';
  respond(new Response('{}', { status: 401 }));
  await waitFor(() => expect(getToken).toHaveBeenCalledWith(true, 'first'));
  expect(await screen.findByText('Could not reach the server.')).toBeTruthy();
  expect(baseFetch).toHaveBeenCalledOnce();
  expect(signOut).not.toHaveBeenCalled();
});

it('a late authentication rejection leaves the replacement account signed in', async () => {
  const service = signedOutService();
  let report = (_user: AuthUser | null) => {};
  const user = (uid: string): AuthUser => ({
    uid, email: 'allowed@example.test', emailVerified: true, displayName: null,
  });
  vi.spyOn(service, 'onAuthStateChanged').mockImplementation(callback => {
    report = callback;
    callback(user('first'));
    return () => {};
  });
  vi.spyOn(service, 'getToken').mockImplementation(async (_force, expected) => expected ?? null);
  const signOut = vi.spyOn(service, 'signOut');
  let respond!: (result: Response) => void;
  const delayed = new Promise<Response>(resolve => { respond = resolve; });
  const baseFetch = vi.fn()
    .mockResolvedValueOnce(new Response('{}', { status: 401 }))
    .mockReturnValueOnce(delayed)
    .mockResolvedValue(new Response('{}', { status: 403 }));
  render(<Root service={service} baseFetch={baseFetch} />);
  await waitFor(() => expect(baseFetch).toHaveBeenCalledTimes(2));
  act(() => report(user('second')));
  expect(await screen.findByText('No access')).toBeTruthy();
  await act(async () => { respond(new Response('{}', { status: 401 })); });
  expect(signOut).not.toHaveBeenCalled();
  expect(screen.queryByRole('heading', { name: 'Session expired' })).toBeNull();
  expect(screen.getByText('No access')).toBeTruthy();
});

it('keeps New run hidden on server errors and offers Retry', async () => {
  const service = signedOutService();
  vi.spyOn(service, 'onAuthStateChanged').mockImplementation(callback => {
    callback({ uid: 'retry-user', email: 'allowed@example.test', emailVerified: true, displayName: null });
    return () => {};
  });
  vi.spyOn(service, 'getToken').mockResolvedValue('synthetic');
  let finish!: (response: Response) => void;
  const baseFetch = vi.fn().mockResolvedValueOnce(new Response('{}', { status: 500 }))
    .mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  render(<Root service={service} baseFetch={baseFetch} />);
  const retry = await screen.findByRole('button', { name: 'Retry' }) as HTMLButtonElement;
  fireEvent.click(retry);
  await waitFor(() => expect(baseFetch).toHaveBeenCalledTimes(2));
  expect(retry.getAttribute('aria-busy')).toBe('true');
  expect(retry.disabled).toBe(true);
  expect(screen.getByRole('button', { name: 'Retry' })).toBe(retry);
  expect(screen.queryByRole('heading', { name: 'New run' })).toBeNull();
  await act(async () => finish(new Response('{}', { status: 500 })));
  expect(retry.disabled).toBe(false);
});
it('restores an existing backend run from its URL after reload and handles browser navigation', async () => {
  window.history.replaceState({}, '', '/?run=saved%2Frun');
  const baseFetch = vi.fn(async (input: RequestInfo | URL) => {
    const path = reqUrl(input);
    return new Response(JSON.stringify(path.endsWith('/me') ? {} : path.includes('/runs/') ? {
      run_id: 'saved/run', can_manage: true, status: 'done', completed_units: 0, total_units: 0, failed_units: 0, cancelled_units: 0,
      usage: { input_tokens: 0, output_tokens: 0 }, cost_usd_est: 0, unpriced_units: 0, units: [],
      launch_id: 'launch', created_at: '2026-11-23T10:00:00Z', input: { upload_id: 'saved-upload' },
      task: 'coding', engine: 'miti', combo: { model: 'claude', tier: 'sonnet', effort: 'low' }, combo_key: 'claude/sonnet/low',
      session_count: 1, session_set_hash: 'hash', repeats: 1, done_units: 0, engine_version: 5, engine_git_sha: 'engine-sha', eval_git_sha: 'eval-sha',
    } : { runs: [] }));
  });
  const view = render(<Root service={await signedInService()} baseFetch={baseFetch} />);
  expect(await screen.findByRole('heading', { name: 'Run - saved/run' })).toBeTruthy();
  expect(baseFetch.mock.calls.some(call => reqUrl(call[0]).endsWith('/v1/runs/saved%2Frun'))).toBe(true);
  expect(baseFetch.mock.calls.some(call => reqUrl(call[0]).includes('/datasets'))).toBe(false);
  window.history.pushState({}, '', '/?view=history');
  window.dispatchEvent(new PopStateEvent('popstate'));
  expect(await screen.findByRole('heading', { name: 'History' })).toBeTruthy();
  view.unmount(); window.history.replaceState({}, '', '/');
});

it('offers avatar signout when access is denied', async () => {
  const provider = await signedInService();
  render(<Root service={provider} baseFetch={vi.fn().mockResolvedValue(new Response('{}', { status: 403 }))} />);
  await screen.findByText('No access');
  fireEvent.keyDown(screen.getByRole('button', { name: 'Account menu' }), { key: 'Enter' });
  fireEvent.click(await screen.findByRole('menuitem', { name: 'Sign out' }));
  await screen.findByRole('button', { name: 'Log in' });
});

it('403 no_access shows the no-access screen with owner wording and a Sign out button', async () => {
  const body = JSON.stringify({ error: { code: 'no_access' } });
  render(<Root service={await signedInService()} baseFetch={vi.fn().mockResolvedValue(new Response(body, { status: 403 }))} />);
  expect(await screen.findByText('No access')).toBeTruthy();
  expect(screen.getByText(/Ask the owner/)).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: 'Sign out' }));
  await screen.findByRole('button', { name: 'Log in' });
});
it('signed-out login page is the prod login and still never calls the API', async () => {
  const baseFetch = vi.fn();
  render(<Root service={signedOutService()} baseFetch={baseFetch} />);
  await screen.findByRole('heading', { name: 'Log in' });
  expect(window.location.pathname).toBe('/login');
  expect(baseFetch).not.toHaveBeenCalled();
});

it('opens Compare separately and restores tab URL navigation and browser back',async()=>{
 const {reportFixture}=await import('tests/helpers/testReports');
 const overview=reportFixture('overview'), analysis=reportFixture('analysis');
 window.history.replaceState({},'', '/?runs=r1&view=compare&tab=overview&source=test');
 const baseFetch=vi.fn(async(input:RequestInfo|URL)=>{
  const path=new URL(reqUrl(input),'https://eval').pathname;return new Response(JSON.stringify(path.endsWith('/reports')?{evaluation:'miti',tabs:[{id:'overview',title:'Overview'},{id:'more-analysis',title:'More analysis'}],codes:[]}:path.includes('/reports/overview')?overview:path.includes('/reports/more-analysis')?analysis:path.endsWith('/me')?{}:{run_id:'r1',status:'done',input:{dataset_id:'saved',session_ids:['s1']},units:[]}));
 });
 render(<Root service={await signedInService()} baseFetch={baseFetch}/>);
 expect(await screen.findByRole('heading',{name:'Compare - Synthetic lines'})).toBeTruthy();expect(screen.queryByRole('heading',{name:'Unit progress'})).toBeNull();
 const history = screen.getByRole('link', { name: 'History' });
 const newRun = screen.getByRole('link', { name: 'New Run' });
 expect(history.getAttribute('aria-current')).toBe('page');
 expect(newRun.getAttribute('aria-current')).toBeNull();
 expect(history.getAttribute('href')).toBe('/?source=test&view=history');
 expect(newRun.getAttribute('href')).toBe('/?source=test');
 fireEvent.click(screen.getByRole('tab',{name:'More analysis'}));await waitFor(()=>expect(window.location.search).toContain('tab=more-analysis'));
 await waitFor(()=>expect(screen.getByRole('tab',{name:'More analysis'}).getAttribute('aria-selected')).toBe('true'));
 window.history.back();await waitFor(()=>expect(screen.getByRole('tab',{name:'Overview'}).getAttribute('aria-selected')).toBe('true'));
});

it('eval login has no sign-up or recovery links and tells users to ask the team', async () => {
  window.history.replaceState({}, '', '/login?next=%2F%3Fview%3Dhistory');
  const baseFetch = vi.fn();
  render(<Root service={signedOutService()} baseFetch={baseFetch} />);
  await screen.findByRole('heading', { name: 'Log in' });
  expect(screen.queryByRole('link', { name: 'Create an account' })).toBeNull();
  expect(screen.queryByText(/New here/)).toBeNull();
  expect(screen.queryByRole('link', { name: 'Forgot your password?' })).toBeNull();
  expect(screen.getByText('Ask the Onolys team for an eval account.')).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Log in' })).toBeTruthy();
  expect(screen.queryByRole('button', { name: 'Continue with Google' })).toBeNull();
  expect(baseFetch).not.toHaveBeenCalled();
});

it.each(['/signup', '/forgot-password', '/verify-email', '/auth/action'])('%s is not handed to the prod app: signed out it lands on login', async path => {
  window.history.replaceState({}, '', path);
  render(<Root service={signedOutService()} baseFetch={vi.fn()} />);
  await screen.findByRole('button', { name: 'Log in' });
  expect(screen.queryByText(/Continuing in the/)).toBeNull();
  expect(screen.queryByRole('link', { name: 'Onolys app' })).toBeNull();
});

it('an unverified account lands on a static not-verified page (no redirect loop) with Sign out', async () => {
  const provider = await signedInService(false);
  const baseFetch = vi.fn();
  render(<Root service={provider} baseFetch={baseFetch} />);
  expect(await screen.findByText("Your eval account isn't verified. Ask the Onolys team.")).toBeTruthy();
  expect(window.location.pathname).toBe('/verify-email');
  expect(baseFetch).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: 'Sign out' }));
  await screen.findByRole('button', { name: 'Log in' });
});

it.each([
  { accountChanges: false, result: 'opens History' },
  { accountChanges: true, result: 'keeps the replacement account on New run' },
])('$result after a launch creates multiple runs', async ({ accountChanges }) => {
  const service = signedOutService();
  let activeUid = 'first';
  const account = (): AuthUser => ({
    uid: activeUid, email: 'allowed@example.test', emailVerified: true, displayName: null,
  });
  let report = (_user: AuthUser | null) => {};
  vi.spyOn(service, 'onAuthStateChanged').mockImplementation(callback => {
    report = callback;
    callback(account());
    return () => {};
  });
  vi.spyOn(service, 'getToken').mockImplementation(async (_force, expected) =>
    expected === activeUid ? activeUid : null,
  );
  const receivedLaunch = vi.fn();
  let respond!: (response: Response) => void;
  const delayed = new Promise<Response>(resolve => { respond = resolve; });
  const options = optionsFixture(['miti', 'oneshot-single']);
  const launch = { launch_id: 'launch', runs: options.defaults.engines.map((engine, index) => ({
    run_id: `run-${index}`, status: 'queued', engine, combo_key: 'claude/sonnet/low',
  })) };
  const baseFetch = vi.fn<typeof fetch>(async input => {
    const path = new URL(reqUrl(input), window.location.href).pathname;
    if (path === '/v1/runs' && input instanceof Request && input.method === 'POST') {
      receivedLaunch();
      return delayed;
    }
    const data = {
      '/v1/me': {},
      '/v1/options': options,
      '/v1/datasets': { datasets: [{ dataset_id: 'sample', title: 'Sample' }], errors: [] },
      '/v1/datasets/sample': { dataset_id: 'sample', title: 'Sample', sessions: [{ session_id: 's1' }] },
      '/v1/runs': { runs: [] },
    };
    return new Response(JSON.stringify(data[path as keyof typeof data]));
  });
  render(<Root service={service} baseFetch={baseFetch} />);
  await screen.findByRole('slider');
  const start = screen.getByRole<HTMLButtonElement>('button', { name: 'Start run' });
  await waitFor(() => expect(start.disabled).toBe(false));
  fireEvent.click(start);
  await waitFor(() => expect(receivedLaunch).toHaveBeenCalledOnce());
  if (accountChanges) {
    activeUid = 'second';
    act(() => report(account()));
    await screen.findByRole('slider');
  }
  await act(async () => { respond(new Response(JSON.stringify(launch))); });
  expect(window.location.search).toBe(accountChanges ? '' : '?view=history');
  expect(screen.getByRole('heading', { name: accountChanges ? 'New run' : 'History' })).toBeTruthy();
});

it('moves between pages with router links and the browser back button', async () => {
  const service = signedOutService();
  vi.spyOn(service, 'onAuthStateChanged').mockImplementation(callback => {
    callback({ uid: 'first', email: 'allowed@example.test', emailVerified: true, displayName: null });
    return () => {};
  });
  vi.spyOn(service, 'getToken').mockResolvedValue('first');
  const data: Record<string, unknown> = {
    '/v1/me': {},
    '/v1/options': optionsFixture(),
    '/v1/datasets': { datasets: [{ dataset_id: 'sample', title: 'Sample' }], errors: [] },
    '/v1/datasets/sample': { dataset_id: 'sample', title: 'Sample', sessions: [{ session_id: 's1' }] },
    '/v1/runs': { runs: [] },
  };
  const baseFetch = vi.fn<typeof fetch>(async input => new Response(JSON.stringify(data[new URL(reqUrl(input), window.location.href).pathname])));
  window.history.replaceState({}, '', '/?view=history');
  render(<Root service={service} baseFetch={baseFetch} />);
  await screen.findByRole('heading', { name: 'History' });
  expect(screen.getByRole('link', { name: 'History' }).getAttribute('aria-current')).toBe('page');
  fireEvent.click(screen.getByRole('link', { name: 'New Run' }));
  await screen.findByRole('slider');
  expect(window.location.search).toBe('');
  expect(screen.getByRole('link', { name: 'New Run' }).getAttribute('aria-current')).toBe('page');
  act(() => window.history.back());
  await screen.findByRole('heading', { name: 'History' });
  expect(window.location.search).toBe('?view=history');
});
