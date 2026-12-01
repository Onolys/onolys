import { Link } from "react-router";
import { useAuth } from "@ds/auth";
import { ROUTES } from "../constants";

const LINK = "text-primary underline underline-offset-4";

export function NotFound() {
  const { phase } = useAuth();
  return (
    <>
      <h1 className="text-2xl font-semibold">Page not found</h1>
      {phase === "verified" && (
        <p className="mt-4">
          <Link to={ROUTES.sessions} className={LINK}>Back to your sessions</Link>
        </p>
      )}
      {phase === "unverified" && (
        <p className="mt-4">
          <Link to={ROUTES.verifyEmail} className={LINK}>Verify your email</Link>
        </p>
      )}
      {phase === "signedOut" && (
        <p className="mt-4">
          <Link to={ROUTES.login} className={LINK}>Log in</Link>
        </p>
      )}
    </>
  );
}
