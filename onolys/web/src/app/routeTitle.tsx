import { useEffect } from "react";
import { matchPath, useLocation } from "react-router";
import { ROUTES } from "../constants";

const SITE = "Onolys";

/** Page names by route, first match wins. Fixed text only: a title never carries an id, a goal or anything from the person's data (no PHI in titles). */
const PAGES: readonly (readonly [pattern: string, name: string])[] = [
  [ROUTES.new, "New session"],
  [ROUTES.sessions, "Sessions"],
  [ROUTES.sessionNew, "Upload a session"],
  [ROUTES.session, "Session"],
  [ROUTES.report, "Report"],
  [ROUTES.interviewNew, "New interview"],
  [ROUTES.interview, "Interview"],
  [ROUTES.settings, "Settings"],
  [ROUTES.login, "Log in"],
  [ROUTES.signup, "Sign up"],
  [ROUTES.forgotPassword, "Reset password"],
  [ROUTES.verifyEmail, "Verify your email"],
  [ROUTES.authAction, "Account"],
  [ROUTES.privacy, "Privacy policy"],
  [ROUTES.terms, "Terms of service"],
  [ROUTES.sample, "Sample report"],
];

/** Use the site name on the home page and append it to matched page names or the missing-page label. */
export function titleForPath(pathname: string): string {
  if (pathname === ROUTES.home) return SITE;
  const hit = PAGES.find(([pattern]) => matchPath({ path: pattern, end: true }, pathname));
  return `${hit ? hit[1] : "Page not found"} · ${SITE}`;
}

/** Keeps the browser tab title in step with the route; renders nothing. */
export function RouteTitle() {
  const { pathname } = useLocation();
  useEffect(() => {
    document.title = titleForPath(pathname);
  }, [pathname]);
  return null;
}
