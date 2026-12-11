import { ApiErrorCode } from '../../../onolys/web/src/api/errorCodes';
import { createAuthReplayFetch } from '@ds/auth';
import { ApiError } from './api';
import { withRequestDeadline } from './requestDeadline';

export interface AuthFetchDeps {
  fetch: typeof fetch;
  /** The one injected token provider. `forceRefresh` asks for a new ID token. */
  getToken: (forceRefresh?: boolean) => Promise<string | null>;
  /** Still 401 after one forced refresh: expire the active eval view. */
  onUnauthorized: () => void;
  /** 403: signed in but not allowed (not on the eval access list, or email not verified). */
  onForbidden: (code?: string) => void;
}

/** Bound authenticated Eval requests through token lookup, HTTP replay and response download. */
export function createAuthFetch({ fetch: doFetch, getToken, onUnauthorized, onForbidden }: AuthFetchDeps): typeof fetch {
  return async (input, init) => {
    // A Request needs an absolute URL; the eval API base may be same-origin relative.
    const target = input instanceof Request ? input : new URL(String(input), globalThis.location?.href).href;
    const request = new Request(target, init);
    let sentMutation = false;
    return withRequestDeadline(async (signal, startBy) => {
      const timed = new Request(request, { signal });
      if (timed.method === 'POST') timed.headers.set('X-Eval-Start-By', String(startBy));
      const replay = createAuthReplayFetch({
        send: request => {
          signal.throwIfAborted();
          sentMutation = request.method === 'POST';
          return doFetch(request);
        },
        getToken: force => {
          signal.throwIfAborted();
          return getToken(force);
        },
        onSessionExpired: () => { if (!signal.aborted) onUnauthorized(); },
      });
      const response = await replay(timed);
      signal.throwIfAborted();
      if (response.status === 403) {
        const body = await response.clone().json().catch(() => null);
        signal.throwIfAborted();
        const code = body?.error?.code;
        onForbidden(code === ApiErrorCode.EMAIL_UNVERIFIED || code === ApiErrorCode.NO_ACCESS ? code : undefined);
      } else if (response.body) {
        // Fetch resolves after headers. Keep the deadline through the JSON download.
        await response.clone().arrayBuffer();
      }
      return response;
    }, {
      signal: request.signal,
      timeoutReason: () => new ApiError(sentMutation
        ? 'The request timed out. The server may still be processing it.'
        : 'The request timed out. Please try again.', 504, sentMutation ? undefined : ApiErrorCode.DEADLINE_EXCEEDED),
    });
  };
}
