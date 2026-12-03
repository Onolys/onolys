/** Authenticated fetch shared by both web apps: bearer attach, one forced-refresh retry on 401, then session expiry. */

/** `forceRefresh` maps to Firebase `getIdToken(true)`; null = signed out. */
export type TokenProvider = (forceRefresh?: boolean) => Promise<string | null>;

export interface AuthReplayOptions {
  /** Sends one request (the transport). */
  send: (request: Request) => Promise<Response>;
  getToken: TokenProvider;
  /** Called once when a request is still 401 after a forced token refresh. */
  onSessionExpired: () => void;
  /** Runs once on the request before its body is cloned for replay, so both attempts carry the same headers. */
  prepare?: (request: Request) => void;
}

/** Build a request with the current Bearer token, dropping any inherited authorization header when signed out. */
function withToken(request: Request, token: string | null): Request {
  const next = new Request(request);
  if (token) next.headers.set("Authorization", `Bearer ${token}`);
  else next.headers.delete("Authorization");
  return next;
}

/** Clone the request for one forced token refresh after a 401 and signal session expiry if the retry also gets a 401. */
export function createAuthReplayFetch({ send, getToken, onSessionExpired, prepare }: AuthReplayOptions) {
  return async (input: Request): Promise<Response> => {
    prepare?.(input);
    const replay = input.clone(); // body is single-use
    const first = await send(withToken(input, await getToken(false)));
    if (first.status !== 401) return first;

    const second = await send(withToken(replay, await getToken(true)));
    if (second.status === 401) onSessionExpired();
    return second;
  };
}
