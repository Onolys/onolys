/** The one `/v1/me` consumer: shows or hides features for the signed-in user. UX only; the API enforces every flag. */
import { useQuery } from "@tanstack/react-query";
import { ME_STALE_TIME_MS, type FlagName } from "../../constants";
import { unwrap } from "../../api/client";
import { useApiClient } from "../../api/useApiClient";

export const ME_KEY = ["me"] as const;

/**
 * Flag values for the signed-in user. A flag `/v1/me` has not returned (before its first answer, if it fails) is off.
 * `isPending` is true only before the first answer, so a gate can wait for it instead of flashing "off".
 */
export function useFlags(): { flags: Partial<Record<FlagName, boolean>>; isPending: boolean } {
  const client = useApiClient();
  const q = useQuery({
    queryKey: ME_KEY,
    staleTime: ME_STALE_TIME_MS,
    retry: false, // a failed answer reads as every flag off
    queryFn: async () => unwrap(await client.GET("/me")),
  });
  return { flags: q.data?.flags ?? {}, isPending: q.isPending };
}
