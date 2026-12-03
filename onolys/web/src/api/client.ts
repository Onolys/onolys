/**
 * Typed API client: openapi-fetch over `/v1`, bearer token
 * from a provider, `Idempotency-Key` on `POST /sessions` only, and exactly one
 * forced-refresh retry on 401 before signalling sign-out.
 */
import createClient from "openapi-fetch";
import { createAuthReplayFetch, type TokenProvider } from "../design-system/auth/authReplay";
import { apiBaseUrlOverride } from "../config";
import { WEB_VERSION } from "./buildInfo";
import { parseErrorBody } from "./errors";
import type { ApiPaths } from "./types";

export const DEFAULT_BASE_URL = "/v1";

/** The API base URL as an absolute same-origin URL: `VITE_API_BASE_URL`, else `/v1`. */
export function apiBaseUrl(): string {
  return new URL(apiBaseUrlOverride() ?? DEFAULT_BASE_URL, window.location.origin).href.replace(/\/$/, "");
}

export interface ApiClientOptions {
  baseUrl?: string;
  getToken: TokenProvider;
  /** Called once when a request is still 401 after a forced token refresh. */
  onSessionExpired: () => void;
  /** Injected for tests; defaults to the global fetch. */
  fetch?: typeof fetch;
}

const IDEMPOTENCY_HEADER = "Idempotency-Key";
const CLIENT_VERSION_HEADER = "X-Client-Version";

/** Restrict idempotency keys to POST requests at the session collection under the configured API base. */
function isCreateSession(request: Request, baseUrl: string): boolean {
  if (request.method !== "POST") return false;
  const path = new URL(request.url, "http://localhost").pathname.replace(/\/+$/, "");
  const base = baseUrl.replace(/^https?:\/\/[^/]+/, "").replace(/\/+$/, "");
  return path === `${base}/sessions`;
}

/** Build the typed client with bearer-token replay, a build header, and idempotency keys for session creation. */
export function createApiClient(opts: ApiClientOptions) {
  const baseUrl = opts.baseUrl ?? DEFAULT_BASE_URL;
  const authedFetch = createAuthReplayFetch({
    send: opts.fetch ?? ((r: Request) => globalThis.fetch(r)),
    getToken: opts.getToken,
    onSessionExpired: opts.onSessionExpired,
    prepare: (request) => {
      request.headers.set(CLIENT_VERSION_HEADER, WEB_VERSION);
      // The key is only meaningful on create; strip it everywhere else.
      if (!isCreateSession(request, baseUrl)) request.headers.delete(IDEMPOTENCY_HEADER);
      else if (!request.headers.has(IDEMPOTENCY_HEADER)) request.headers.set(IDEMPOTENCY_HEADER, globalThis.crypto.randomUUID());
    },
  });

  return createClient<ApiPaths>({ baseUrl, fetch: authedFetch });
}

export type ApiClient = ReturnType<typeof createApiClient>;

interface FetchResult<D> {
  data?: D;
  error?: unknown;
  response: Response;
}

/** Return `data` or throw an ApiError parsed from the `public-error-response` body. */
export function unwrap<D>(result: FetchResult<D>): D {
  if (result.response.ok) return result.data as D;
  throw parseErrorBody(result.response.status, result.error);
}
