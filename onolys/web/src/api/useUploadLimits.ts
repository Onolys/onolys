/** Server-published upload limits for the client pre-checks. Fetched once, kept long. */
import { useQuery } from "@tanstack/react-query";
import { UPLOAD_LIMITS_STALE_MS } from "../constants";
import { unwrap } from "./client";
import { useApiClient } from "./useApiClient";
import type { UploadLimits } from "./types";

export const UPLOAD_LIMITS_KEY = ["upload-limits"] as const;

/** Cache the server's file limits and let the form proceed without local limit checks if the request fails. */
export function useUploadLimits(enabled = true): UploadLimits | undefined {
  const client = useApiClient();
  const q = useQuery({
    queryKey: UPLOAD_LIMITS_KEY,
    enabled,
    staleTime: UPLOAD_LIMITS_STALE_MS,
    retry: false, // fail open: a missing answer just skips the client checks
    queryFn: async () => {
      return unwrap(await client.GET("/upload-limits"));
    },
  });
  return q.data;
}
