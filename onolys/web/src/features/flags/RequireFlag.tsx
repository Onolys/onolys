import type { ReactNode } from "react";
import { Navigate } from "react-router";
import { NOTE } from "@ds";
import { ROUTES, type FlagName } from "../../constants";
import { useFlags } from "./useFlags";

/** Shows its page only when the flag is on; waits for the first `/me` answer, then sends the user to the chooser if it is off. UX only: the API enforces the flag. */
export function RequireFlag({ flag, children }: { flag: FlagName; children: ReactNode }) {
  const { flags, isPending } = useFlags();
  if (isPending) {
    return (
      <p role="status" aria-live="polite" className={NOTE}>
        Loading…
      </p>
    );
  }
  return flags[flag] ? children : <Navigate to={ROUTES.new} replace />;
}
