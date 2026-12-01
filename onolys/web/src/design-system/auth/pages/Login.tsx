import { useEffect, type FormEvent } from "react";
import { Link, useLocation } from "react-router";
import { useAuth } from "../AuthProvider";
import { withNext } from "../next";
import { Button } from "../../ui/button";
import { AUTH_PATHS, H1, LINK } from "../../constants";
import { EmailField, ErrorSummary, FORM, GoogleButton, PasswordField, StatusNote } from "./parts";
import { emailProblem, useAuthSubmit } from "./useAuthSubmit";

/** Router state set by the password-reset flow. */
export interface LoginState {
  email?: string;
  passwordUpdated?: boolean;
}

/** `showSignup`/`showForgot`/`showGoogle` default on (prod app). Eval turns them off: accounts are operator-created there. `note` replaces them. */
export function Login({ showSignup = true, showForgot = true, showGoogle = true, note }: { showSignup?: boolean; showForgot?: boolean; showGoogle?: boolean; note?: string }) {
  const { service } = useAuth();
  const { search, state } = useLocation();
  const from = (state ?? {}) as LoginState;
  const { busy, form, submit, google } = useAuthSubmit();
  const { fail } = form;

  // A failed redirect sign-in (mobile Google) lands back here with no other trace.
  useEffect(() => {
    void service.consumeRedirectError().then((code) => {
      if (code) fail({ code });
    }).catch(fail);
  }, [service, fail]);

  function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const email = String(data.get("email") ?? "").trim();
    const password = String(data.get("password") ?? "");
    const problem = emailProblem(email);
    if (problem) return form.failWith(problem, "email");
    if (!password) return form.failWith("Enter your password.", "password");
    return submit(() => service.signIn(email, password));
  }

  return (
    <>
      <h1 className={H1}>Log in</h1>
      <form className={FORM} onSubmit={(e) => void onSubmit(e)} noValidate>
        {from.passwordUpdated && !form.error && <StatusNote>Password updated. Log in with your new password.</StatusNote>}
        {form.error && <ErrorSummary error={form.error} search={search} />}
        <EmailField id="login-email" formError={form} defaultValue={from.email ?? ""} />
        <PasswordField label="Password" id="login-password" formError={form} autoComplete="current-password" />
        <Button type="submit" disabled={busy}>
          Log in
        </Button>
        {showGoogle && <GoogleButton busy={busy} onClick={() => void google()} />}
        {showForgot && <p>
          <Link to={withNext(AUTH_PATHS.forgotPassword, search)} className={LINK}>
            Forgot your password?
          </Link>
        </p>}
        {note && <p>{note}</p>}
        {showSignup && <p>
          New here?{" "}
          <Link to={withNext(AUTH_PATHS.signup, search)} className={LINK}>
            Create an account
          </Link>
        </p>}
      </form>
    </>
  );
}
