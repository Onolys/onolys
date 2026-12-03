import { useCallback, useState } from "react";
import { errorCode, mapAuthError, type MappedAuthError } from "../errors";
import { ERROR_ID } from "./parts";

/** Keep provider and validation errors in one state and link the affected input to the accessible error summary. */
export function useFormError() {
  const [error, setError] = useState<MappedAuthError | null>(null);
  const fail = useCallback((err: unknown) => setError(mapAuthError(errorCode(err))), []);
  return {
    error,
    clear: () => setError(null),
    fail,
    failWith: (message: string, field?: MappedAuthError["field"]) => setError({ message, field }),
    /** aria attributes for an input, set while the current error is about that field. */
    fieldProps: (name: NonNullable<MappedAuthError["field"]>) =>
      error?.field === name ? ({ "aria-invalid": true, "aria-describedby": ERROR_ID } as const) : {},
  };
}
