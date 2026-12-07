import { Outlet } from "react-router";
import { NOTE } from "@ds";
import { NoAccess } from "./NoAccess";
import { useFlags } from "./useFlags";

/** Shows the app only when `app_access` is on. Waits for the first `/me` answer; a failed answer reads as off. UX only: the API enforces it. */
export function RequireAccess() {
  const { flags, isPending } = useFlags();
  if (isPending) {
    return (
      <p role="status" aria-live="polite" className={NOTE}>
        Loading…
      </p>
    );
  }
  return flags.app_access ? <Outlet /> : <NoAccess />;
}
