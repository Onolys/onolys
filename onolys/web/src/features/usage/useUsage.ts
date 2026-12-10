/** The one usage-endpoint consumer. Invalidate `USAGE_KEY` after a run starts. */
import { useQuery } from "@tanstack/react-query";
import { unwrap } from "../../api/client";
import { useApiClient } from "../../api/useApiClient";

export const USAGE_KEY = ["usage"] as const;

/** Share the cached quota request across screens that show limits or gate new work. */
export function useUsage(enabled = true) {
  const client = useApiClient();
  return useQuery({
    queryKey: USAGE_KEY,
    queryFn: async () => unwrap(await client.GET("/usage")),
    enabled,
    staleTime: 0,
    refetchOnWindowFocus: true,
  });
}
