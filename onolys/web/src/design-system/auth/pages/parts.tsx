import { useEffect, useRef, type ComponentProps, type ReactNode } from "react";
import { Link } from "react-router";
import { Alert, AlertDescription } from "../../ui/alert";
import { Button } from "../../ui/button";
import { Input } from "../../ui/input";
import { Field as OnolysField } from "../../components/field";
import type { MappedAuthError } from "../errors";
import type { useFormError } from "./useFormError";
import { AUTH_PATHS, MIN_PASSWORD_LENGTH, LINK } from "../../constants";
import { withNext } from "../next";

export const ERROR_ID = "form-error";

/** Form layout shared by the auth screens. */
export const FORM = "mt-4 grid max-w-sm grid-cols-1 gap-4 break-words";
/** Stack for non-form states (results, expired links): heading, notice, action. */
export const STACK = "grid max-w-sm grid-cols-1 gap-4 break-words";

/** Error summary: role=alert, takes focus when it appears or changes (accessibility). */
export function ErrorSummary({ error, search }: { error: MappedAuthError; search: string }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    ref.current?.focus();
  }, [error]);
  return (
    <Alert
      variant="destructive"
      id={ERROR_ID}
      tabIndex={-1}
      ref={ref}
      className="border-destructive focus-visible:ring-[3px] focus-visible:ring-ring"
    >
      <AlertDescription>
        <p>{error.message}</p>
        {error.offerLogin && (
          <p>
            <Link to={withNext(AUTH_PATHS.login, search)} className={LINK}>
              Log in instead
            </Link>
          </p>
        )}
      </AlertDescription>
    </Alert>
  );
}

/** Non-error notice (role=status): info/success styling via semantic tokens, since Alert only has default/destructive. */
export function StatusNote({ children }: { children: ReactNode }) {
  return (
    <Alert role="status" className="bg-muted text-foreground">
      <AlertDescription className="text-foreground">{children}</AlertDescription>
    </Alert>
  );
}

/** Label + Input pair on the shared Field; `id` links them so the accessible name stays the label text. */
export function Field({ label, id, ...input }: { label: string; id: string } & ComponentProps<typeof Input>) {
  return <OnolysField label={label} id={id}>{(fieldId) => <Input id={fieldId} {...input} />}</OnolysField>;
}

type Form = ReturnType<typeof useFormError>;

/** Email input wired to the form's error state; ids differ per flow. */
export function EmailField({ id, formError, ...input }: { id: string; formError: Form } & Omit<ComponentProps<typeof Input>, "id">) {
  return <Field label="Email" id={id} name="email" type="email" autoComplete="email" required {...formError.fieldProps("email")} {...input} />;
}

/** Password input wired to the form's error state; `name` picks the field (password or confirm), the caller sets autocomplete. */
export function PasswordField({ id, formError, name = "password", ...input }: { id: string; formError: Form; name?: "password" | "confirm"; label: string } & Omit<ComponentProps<typeof Input>, "id" | "name">) {
  return <Field id={id} name={name} type="password" required {...formError.fieldProps(name)} {...input} />;
}

/** Set-a-password hint shown under new-password fields. */
export const PASSWORD_HINT = `At least ${MIN_PASSWORD_LENGTH} characters. No other rules.`;

/** Start Google sign-in through a separate button that skips form submission and is disabled during auth work. */
export function GoogleButton({ busy, onClick }: { busy: boolean; onClick: () => void }) {
  return (
    <Button type="button" variant="outline" disabled={busy} onClick={onClick}>
      Continue with Google
    </Button>
  );
}
