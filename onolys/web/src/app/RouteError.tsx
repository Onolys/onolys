import { useEffect, useRef } from "react";
import { isRouteErrorResponse, useRouteError } from "react-router";
import { ErrorRecovery } from "@ds";
import { recoveryDetails } from "../api/errors";
import { track } from "./analytics";

/** Page crashes keep the shell; a shell crash gets a standalone main landmark. */
export function RouteError({ standalone = false }: { standalone?: boolean }) {
  const error = useRouteError();
  const reported = useRef<{ error: unknown }>(undefined);
  useEffect(() => {
    if (reported.current && Object.is(reported.current.error, error)) return;
    reported.current = { error };
    track("app_error", { kind: "route" });
  }, [error]);
  const recovery = <ErrorRecovery {...recoveryDetails(error, isRouteErrorResponse(error) ? error.status : undefined)} />;
  return standalone ? <main className="mx-auto max-w-2xl p-6">{recovery}</main> : recovery;
}
