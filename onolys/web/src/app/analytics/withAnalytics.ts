import type { AuthService } from "@ds/auth";
import { identifyAnalyticsUser, track } from "./index";
import type { EventParams } from "./events";
import { reasonForError } from "./reasonForError";

type AuthStep = EventParams<"auth_error">["step"];

/** Keep analytics failures from affecting authentication. */
function report(record: () => void): void {
  try {
    record();
  } catch {
    // Auth callers must receive the original result or error.
  }
}

/** Observe user-initiated auth operations while retaining the original service as their receiver. */
export function withAnalytics(service: AuthService): AuthService {
  function observe<Args extends unknown[], Result>(
    operation: (...args: Args) => Promise<Result>,
    step: AuthStep | undefined,
    onSuccess?: (result: Result) => void,
  ): (...args: Args) => Promise<Result> {
    return async (...args) => {
      let result: Result;
      try {
        result = await operation.apply(service, args);
      } catch (error) {
        if (step) report(() => track("auth_error", { step, reason: reasonForError(error) }));
        throw error;
      }
      if (onSuccess) report(() => onSuccess(result));
      return result;
    };
  }

  return {
    onAuthStateChanged: service.onAuthStateChanged.bind(service),
    signUp: observe(service.signUp, "sign_up", () => track("sign_up", { method: "email" })),
    signIn: observe(service.signIn, "login", () => track("login", { method: "email" })),
    signInWithGoogle: observe(service.signInWithGoogle, "google", () => track("login", { method: "google" })),
    consumeRedirectError: observe(service.consumeRedirectError, "google", (code) => {
      if (code !== undefined) track("auth_error", { step: "google", reason: reasonForError(code) });
    }),
    sendPasswordReset: observe(service.sendPasswordReset, "password_reset", () => track("password_reset_requested", {})),
    sendVerificationEmail: observe(service.sendVerificationEmail, "verification_email", () => track("verification_email_sent", {})),
    refreshUser: service.refreshUser.bind(service),
    applyEmailVerification: observe(service.applyEmailVerification, "verification_email"),
    checkEmailVerificationCode: service.checkEmailVerificationCode.bind(service),
    verifyPasswordResetCode: service.verifyPasswordResetCode.bind(service),
    confirmPasswordReset: observe(service.confirmPasswordReset, "password_reset", () => track("password_reset_completed", {})),
    checkEmailChangeCode: service.checkEmailChangeCode.bind(service),
    applyEmailChange: observe(service.applyEmailChange, "email_change", () => track("email_change_applied", {})),
    getToken: service.getToken.bind(service),
    signOut: observe(service.signOut, undefined, () => {
      identifyAnalyticsUser(undefined);
      track("logout", {});
    }),
  };
}
