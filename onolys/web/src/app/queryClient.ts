import { QueryClient } from "@tanstack/react-query";
import { QUERY_GC_TIME_MS, QUERY_MAX_RETRIES, QUERY_STALE_TIME_MS } from "../constants";
import { ApiError } from "../api/errors";

/** One retry for network/5xx failures; a 4xx will not change on retry. */
function retryTransient(failureCount: number, error: Error): boolean {
  if (error instanceof ApiError && error.status < 500) return false;
  return failureCount < QUERY_MAX_RETRIES;
}

/** In-memory only, short-lived cache: no PHI persisted. */
export function makeQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { gcTime: QUERY_GC_TIME_MS, staleTime: QUERY_STALE_TIME_MS, retry: retryTransient, refetchOnWindowFocus: false },
    },
  });
}
