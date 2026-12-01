import { createAuthReplayFetch } from '@ds/auth';

export interface AuthFetchDeps {
  fetch: typeof fetch;
  /** The one injected token provider. `forceRefresh` asks for a new ID token. */
  getToken: (forceRefresh?: boolean) => Promise<string | null>;
  /** Still 401 after one forced refresh: expire the active eval view. */
  onUnauthorized: () => void;
  /** 403: signed in but not allowed (not on the eval access list, or email not verified). */
  onForbidden: (code?: string) => void;
}

/** Shared bearer + 401 replay (`@ds/auth`), plus eval's 403 policy: report it once, never retry. */
export function createAuthFetch({ fetch: doFetch, getToken, onUnauthorized, onForbidden }: AuthFetchDeps): typeof fetch {
  const replay = createAuthReplayFetch({ send: (request) => doFetch(request), getToken, onSessionExpired: onUnauthorized });
  return async (input, init) => {
    const res = await replay(new Request(input, init));
    if (res.status === 403) {
      const body = await res.clone().json().catch(() => null);
      const code = body?.error?.code;
      onForbidden(code === 'email_unverified' || code === 'not_allowlisted' ? code : undefined);
    }
    return res;
  };
}
