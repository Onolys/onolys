import { ERROR_CATALOG as catalog } from '../generated/metadata';

type ErrorEntry = (typeof catalog)[keyof typeof catalog];
const ERROR_CATALOG: Readonly<Record<string, {
  [Key in keyof ErrorEntry]: string;
}>> = catalog;
export type ErrorInfo = (typeof ERROR_CATALOG)[string] & { code: string };

const GENERIC_FIX = 'Rerun the unit. If it repeats, open the unit logs and report the unit id.';

/** Catalog entry for a stored code. Unknown codes show the code verbatim; empty or missing codes give a generic entry. */
export function describeError(code: string | null | undefined): ErrorInfo {
  const c = (code ?? '').trim();
  if (!c) return {
    code: '', title: 'Unknown error', explanation: 'No error code is available for this unit.', fix: GENERIC_FIX,
  };
  if (Object.hasOwn(ERROR_CATALOG, c)) return { code: c, ...ERROR_CATALOG[c] };
  return { code: c, title: c, explanation: 'This error code is not recognised in the catalog yet.', fix: GENERIC_FIX };
}
