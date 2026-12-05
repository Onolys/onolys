/** The one `/v1/me` consumer: shows or hides features for the signed-in user. UX only; the API enforces every flag. */
import { useQuery } from "@tanstack/react-query";
import { FLAG_DEFAULTS, ME_STALE_TIME_MS, type FlagName } from "../../constants";
import { unwrap } from "../../api/client";
import { useApiClient } from "../../api/useApiClient";

export const ME_KEY = ["me"] as const;

/**
 * Flag values for the signed-in user. Until `/v1/me` first answers, and if it fails, the code defaults apply.
 * `isPending` is true only before the first answer, so a gate can wait for it instead of flashing the default.
 */
export function useFlags(): { flags: Record<FlagName, boolean>; isPending: boolean } {
  const client = useApiClient();
  const q = useQuery({
    queryKey: ME_KEY,
    staleTime: ME_STALE_TIME_MS,
    retry: false, // fail open to the defaults; a missing answer must not block the app
    queryFn: async () => unwrap(await client.GET("/me")),
  });
  return { flags: { ...FLAG_DEFAULTS, ...q.data?.flags }, isPending: q.isPending };
}
