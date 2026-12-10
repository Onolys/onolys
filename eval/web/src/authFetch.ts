import { ApiErrorCode } from '../../../onolys/web/src/api/errorCodes';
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
    // A Request needs an absolute URL; the eval API base may be same-origin relative.
    const target = input instanceof Request ? input : new URL(String(input), globalThis.location?.href).href;
    const res = await replay(new Request(target, init));
    if (res.status === 403) {
      const body = await res.clone().json().catch(() => null);
      const code = body?.error?.code;
      onForbidden(code === ApiErrorCode.EMAIL_UNVERIFIED || code === ApiErrorCode.NO_ACCESS ? code : undefined);
    }
    return res;
  };
}
