import { useState, type FormEvent } from "react";
import { Link, useLocation } from "react-router";
import { useAuth } from "../AuthProvider";
import { readNext, withNext } from "../next";
import { Button } from "../../ui/button";
import { AUTH_PATHS, MIN_PASSWORD_LENGTH, H1, LINK, NOTE } from "../../constants";
import { EmailField, ErrorSummary, FORM, GoogleButton, PASSWORD_HINT, PasswordField } from "./parts";
import { emailProblem, useAuthSubmit } from "./useAuthSubmit";

/** Validate the email and matching passwords before submission and offer Google as a separate sign-up route. */
export function Signup() {
  const { service } = useAuth();
  const { search } = useLocation();
  const [show, setShow] = useState(false);
  const { busy, form, submit, google } = useAuthSubmit();

  function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const email = String(data.get("email") ?? "").trim();
    const password = String(data.get("password") ?? "");
    const confirm = String(data.get("confirm") ?? "");
    const problem = emailProblem(email);
    if (problem) return form.failWith(problem, "email");
    if (password.length < MIN_PASSWORD_LENGTH) {
      return form.failWith(`Use at least ${MIN_PASSWORD_LENGTH} characters for your password.`, "password");
    }
    if (confirm !== password) return form.failWith("Passwords don't match.", "confirm");
    return submit(() => service.signUp(email, password, readNext(search))); // the guard then moves us to /verify-email
  }

  return (
    <>
      <h1 className={H1}>Sign up</h1>
      <form className={FORM} onSubmit={(e) => void onSubmit(e)} noValidate>
        {form.error && <ErrorSummary error={form.error} search={search} />}
        <EmailField id="signup-email" formError={form} />
        <PasswordField label="Password" id="signup-password" formError={form} type={show ? "text" : "password"} autoComplete="new-password" minLength={MIN_PASSWORD_LENGTH} />
        <PasswordField label="Confirm password" id="signup-confirm" name="confirm" formError={form} type={show ? "text" : "password"} autoComplete="new-password" />
        <Button type="button" variant="outline" aria-pressed={show} onClick={() => setShow((v) => !v)}>
          Show passwords
        </Button>
        <p className={NOTE}>{PASSWORD_HINT}</p>
        <Button type="submit" disabled={busy}>
          Create account
        </Button>
        <GoogleButton busy={busy} onClick={() => void google()} />
        <p>
          Already have an account?{" "}
          <Link to={withNext(AUTH_PATHS.login, search)} className={LINK}>
            Log in
          </Link>
        </p>
      </form>
    </>
  );
}
