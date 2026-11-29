import { setupServer } from "msw/node";

/** Stateless network edge: each test installs only the responses it needs. */
export const server = setupServer();

// Temporary per-file migration switch. Removed with the old server in the final cleanup.
let strict = false;
export function enableStrictServer(): void {
  strict = true;
}
export function usesStrictServer(): boolean {
  return strict;
}
