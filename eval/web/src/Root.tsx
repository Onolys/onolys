// Must load before every other stylesheet: it declares the cascade layer order (theme, base, components, utilities).
import './app.css';
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { BrowserRouter, Route, Routes, useSearchParams } from 'react-router';
import { QueryClientProvider } from '@tanstack/react-query';
import { AuthProvider, Login, PublicOnly, RequireUnverified, RequireVerified, useAuth, useSignOut, type AuthService } from '@ds/auth';
import { ApiError, createEvalApi } from './api';
import { parseCompareUrl } from './compare/compareUrl';
import { createEvalQueryClient } from './queries';
import { History } from './history/History';
import { RunView } from './run/RunView';
import { CompareApp } from './compare/CompareApp';
import { useEvalNavigate, type CompareNavigate } from './compare/CompareLink';
import { getConfig } from './config';
import { NewRun } from './new-run/NewRun';
import { ErrorBoundary } from './ErrorBoundary';
import { NoAccess } from './NoAccess';
import { Shell } from './Shell';
import { createAuthFetch } from './authFetch';
import { Button, ErrorRecovery, SlowStartNotice } from '@ds';

const /** Send requests through the browser by default, with a replaceable transport at the app entry point. */ browserFetch: typeof fetch = (input, init) => fetch(input, init);
/** Set up query caching and route visitors according to their sign-in and verification state. */
export function Root({ service, baseFetch = browserFetch }: { service: AuthService; baseFetch?: typeof fetch }) {
  const [queryClient] = useState(createEvalQueryClient);
  return <ErrorBoundary standalone><QueryClientProvider client={queryClient}><AuthProvider service={service}><BrowserRouter><Routes>
    <Route element={<Shell />}>
      <Route element={<PublicOnly />}><Route path="/login" element={<Login showSignup={false} showForgot={false} showGoogle={false} note="Ask the Onolys team for an eval account." />} /></Route>
      <Route element={<RequireUnverified />}><Route path="/verify-email" element={<EvalUnverified />} /></Route>
      <Route element={<RequireVerified />}><Route path="/" element={<AllowedApp baseFetch={baseFetch} />} /><Route path="*" element={<ErrorRecovery status={404} />} /></Route>
    </Route>
  </Routes></BrowserRouter></AuthProvider></QueryClientProvider></ErrorBoundary>;
}
/** Unverified accounts cannot self-verify on eval (no emails): the old /verify-email redirect target would loop. */
function EvalUnverified() {
  const { signOut, error } = useSignOut();
  return <div className="app-message" role="alert">
    <h2>Account not verified</h2>
    <p>Your eval account isn't verified. Ask the Onolys team.</p>
    {error && <p>{error}</p>}
    <Button type="button" onClick={() => void signOut()}>Sign out</Button>
  </div>;
}
/** Remount the protected app when the signed-in account changes so session state starts fresh. */
function AllowedApp({ baseFetch }: { baseFetch: typeof fetch }) {
  const { user } = useAuth();
  return user ? <AuthenticatedApp key={user.uid} uid={user.uid} baseFetch={baseFetch} /> : null;
}

/** Check backend access before showing eval screens and stop requests from an inactive session. */
function AuthenticatedApp({ baseFetch, uid }: { baseFetch: typeof fetch; uid: string }) {
  const { service } = useAuth();
  const sessionActive = useRef(false);
  useLayoutEffect(() => {
    sessionActive.current = true;
    return () => { sessionActive.current = false; };
  }, []);
  const [denied, setDenied] = useState<{ code?: string; expired?: boolean } | null>(null);
  // Creating the transport only registers callbacks. The ref is read when requests run.
  // eslint-disable-next-line react-hooks/refs
  const api = useMemo(() => createEvalApi(getConfig().evalApiUrl, createAuthFetch({
    fetch: baseFetch,
    getToken: async force => {
      if (sessionActive.current) {
        const token = await service.getToken(force, uid);
        if (token && sessionActive.current) return token;
      }
      throw new DOMException('The eval account is no longer active.', 'AbortError');
    },
    onUnauthorized: () => {
      if (sessionActive.current) {
        sessionActive.current = false;
        setDenied({ expired: true });
      }
    },
    onForbidden: code => { if (sessionActive.current) setDenied({ code }); },
  })), [baseFetch, service, uid]);
  const [access, setAccess] = useState<'loading' | 'retrying' | 'allowed' | 'error'>('loading');
  const [accessError, setAccessError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [searchParams] = useSearchParams();
  const state = parseCompareUrl(searchParams);
  const routerNavigate = useEvalNavigate();
  const navigate = useCallback<CompareNavigate>((state, replace) => {
    if (sessionActive.current) routerNavigate(state, replace);
  }, [routerNavigate]);
  const openRun = (id: string) => navigate({ run: id, view: 'run' });
  const openLaunch = (ids: string[]) => {
    if (ids.length === 1) openRun(ids[0]);
    else navigate({ view: 'history' });
  };
  useEffect(() => {
    let active = true;
    api.me().then(() => { if (active) setAccess('allowed'); }).catch(e => { if (active) { setAccessError(e instanceof ApiError ? e.message : ''); setAccess('error'); } });
    return () => { active = false; };
  }, [api, attempt]);
  if (denied) return <NoAccess {...denied} />;
  return <>
      {access === 'loading' && <><p role="status">Checking access…</p><SlowStartNotice pending /></>}
      {(access === 'error' || access === 'retrying') && <div role="alert"><p>{accessError || 'Could not reach the server.'}</p><Button pending={access === 'retrying'} onClick={() => { setAccess('retrying'); setAttempt(n => n + 1); }}>Retry</Button></div>}
      {access === 'retrying' && <SlowStartNotice pending />}
      {access === 'allowed' && <>
        {state.view === 'compare' ? <CompareApp api={api} state={state} navigate={navigate} /> : state.run ? <RunView key={state.run} api={api} runId={state.run} onOpen={openRun} /> : state.view === 'history' ? <History api={api} onOpen={openRun} /> : <NewRun api={api} onLaunchCreated={openLaunch} />}
      </>}
  </>;
}
