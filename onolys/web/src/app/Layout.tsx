import { useEffect, useRef, type ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router";
import { AccountMenu, AppHeader, NAV_LINK, SkipLink } from "@ds";
import { useAuth, useSignOut } from "@ds/auth";
import { Footer } from "./Footer";
import { RouteTitle } from "./routeTitle";
import { AnalyticsEffects } from "./analytics/AnalyticsEffects";
import { ConsentBanner } from "./analytics/ConsentBanner";
import { ROUTES, REPORT_PATH_RE } from "../constants";

/** Plain text nav link (not a button); the shared NAV_LINK classes mute it and mark the current page. */
function NavItem({ to, children }: { to: string; children: ReactNode }) {
  return (
    <NavLink to={to} end className={NAV_LINK}>
      {children}
    </NavLink>
  );
}

const ACCOUNT_LINKS = [{ href: ROUTES.settings, label: "Settings" }];

/** Provide shared navigation and move focus to the page heading after a route change. */
export function Layout() {
  const { pathname } = useLocation();
  const { status, phase, user } = useAuth();
  const { signOut, error: signOutError } = useSignOut();
  const mainRef = useRef<HTMLElement>(null);

  // A11y: after each route change move focus to the page h1.
  useEffect(() => {
    const h1 = mainRef.current?.querySelector("h1");
    if (h1) {
      h1.setAttribute("tabindex", "-1");
      h1.focus();
    }
  }, [pathname, status]);

  let navigation: ReactNode = null; // loading and unverified: brand only (verify is not a signed-in state)
  if (phase === "signedOut") {
    navigation = (
      <>
        <NavItem to={ROUTES.login}>Log in</NavItem>
        <NavItem to={ROUTES.signup}>Sign up</NavItem>
      </>
    );
  } else if (phase === "verified") {
    navigation = (
      <>
        <NavItem to={ROUTES.new}>New Session</NavItem>
        <NavItem to={ROUTES.sessions}>Sessions</NavItem>
      </>
    );
  }

  return (
    // Reserve room to scroll the footer above the banner while it's visible.
    <div className="flex min-h-screen flex-col [--consent-banner-height:min(50dvh,11rem)] has-[#analytics-consent-banner]:pb-(--consent-banner-height) sm:[--consent-banner-height:min(50dvh,6rem)]">
      <RouteTitle />
      <AnalyticsEffects />
      <SkipLink />
      <AppHeader
        // verified: page nav sits at the true centre of the bar (brand left, account menu right); signed-out nav stays right via the brand's mr-auto
        centerNavigation={phase === "verified"}
        brand={
          <Link to={ROUTES.home} className="font-bold text-primary no-underline">
            Onolys
          </Link>
        }
        navigation={navigation}
        accountMenu={
          phase === "verified" ? (
            <AccountMenu
              email={user?.email ?? null}
              links={ACCOUNT_LINKS}
              renderLink={(link) => <Link to={link.href}>{link.label}</Link>}
              onSignOut={() => void signOut()}
            />
          ) : undefined
        }
      />
      {signOutError && <p role="alert">{signOutError}</p>}
      <main
        id="main"
        ref={mainRef}
        // focus-to-h1 on route change: no ring for programmatic focus, keep it for keyboard focus-visible
        className={`mx-auto w-full flex-1 px-4 py-6 [&_h1:focus:not(:focus-visible)]:outline-none ${pathname === ROUTES.sample || REPORT_PATH_RE.test(pathname) ? "max-w-none lg:w-4/5" : "max-w-5xl"}`}
      >
        <Outlet />
      </main>
      <Footer />
      <ConsentBanner />
    </div>
  );
}
