import { useState } from "react";
import { useAuth } from "../AuthProvider";
import { EMAIL_PATTERN, isPopupCancel } from "../errors";
import { useFormError } from "./useFormError";

/** Email check shared by Login and Signup; null when the address is fine. */
export function emailProblem(email: string): string | null {
  if (!email) return "Enter your email.";
  return EMAIL_PATTERN.test(email) ? null : "Enter a valid email address.";
}

/** Busy flag, form error and the submit/Google actions shared by Login and Signup. */
export function useAuthSubmit() {
  const { service } = useAuth();
  const [busy, setBusy] = useState(false);
  const form = useFormError();

  async function run(action: () => Promise<unknown>, ignore?: (err: unknown) => boolean) {
    form.clear();
    setBusy(true);
    try {
      await action();
    } catch (err) {
      if (!ignore?.(err)) form.fail(err);
    } finally {
      setBusy(false);
    }
  }

  return {
    busy,
    form,
    submit: (action: () => Promise<unknown>) => run(action),
    google: async () => {
      if (!busy) await run(() => service.signInWithGoogle(), isPopupCancel);
    },
  };
}
