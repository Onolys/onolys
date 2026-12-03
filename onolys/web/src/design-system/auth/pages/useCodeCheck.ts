import { useCallback, useEffect, useState } from "react";
import { errorCode, mapAuthError } from "../errors";

/** Firebase action-code failures that mean the link itself is dead (not a transient error). */
const EXPIRED = new Set(["auth/invalid-action-code", "auth/expired-action-code"]);

/** Distinguish dead email links from transient failures so the screen can offer the right recovery action. */
export function isExpiredCode(err: unknown): boolean {
  return EXPIRED.has(errorCode(err) ?? "");
}

/**
 * Checks an email-link code on load (checking does not consume it). `check` must be stable per code (useCallback);
 * a result from a superseded check is dropped. `retry` re-runs after a transient failure; `expire` marks the code dead
 * when applying it later reports it expired.
 */
export function useCodeCheck<T>(check: () => Promise<T>) {
  const [value, setValue] = useState<T | null>(null);
  const [invalid, setInvalid] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let live = true;
    check().then(
      (v) => live && setValue(v),
      (err) => {
        if (!live) return;
        if (isExpiredCode(err)) setInvalid(true);
        else setError(mapAuthError(errorCode(err)).message);
      },
    );
    return () => {
      live = false;
    };
  }, [check, attempt]);

  const retry = useCallback(() => {
    setError(null);
    setAttempt((n) => n + 1);
  }, []);
  const expire = useCallback(() => setInvalid(true), []);
  return { value, invalid, error, retry, expire };
}
