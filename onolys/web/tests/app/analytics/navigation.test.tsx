// @vitest-environment-options {"url":"https://app.onolys.com/"}
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render } from "@testing-library/react";
import { StrictMode } from "react";
import { createBrowserRouter, Navigate, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AuthService, AuthUser } from "@ds/auth";
import { ANALYTICS_CONSENT_KEY, ROUTES } from "@/constants";

const ID = "G-EXAMPLE1";
const ORIGIN = "https://app.onolys.com";
const SCRIPT = 'script[src^="https://www.googletagmanager.com/gtag/js"]';
const user: AuthUser = { uid: "account-one", email: null, displayName: null, emailVerified: false };

function commands() {
  return window.dataLayer?.map((entry) => Array.from(entry as IArguments)) ?? [];
}

function pageViews() {
  return commands().filter(([command, name]) => command === "event" && name === "page_view")
    .map(([, , params]) => params);
}

async function settleNavigation() {
  await act(() => vi.advanceTimersByTimeAsync(150));
}

function spyOnListeners() {
  return {
    window: vi.spyOn(window as Window, "addEventListener"),
    document: vi.spyOn(document, "addEventListener"),
  };
}

async function mountApp(path: string) {
  history.replaceState(null, "", path);
  const { initAnalytics } = await import("@/app/analytics");
  const { Layout } = await import("@/app/Layout");
  const { AuthProvider, PublicOnly, RequireVerified } = await import("@ds/auth");
  initAnalytics();
  let notify: ((value: AuthUser | null) => void) | undefined;
  const service = {
    onAuthStateChanged(callback) {
      notify = callback;
      return () => { notify = undefined; };
    },
  } satisfies Pick<AuthService, "onAuthStateChanged">;
  const router = createBrowserRouter([{
    element: <Layout />,
    children: [
      { path: ROUTES.home, element: <Navigate to={ROUTES.new} replace /> },
      { element: <RequireVerified />, children: [{ path: ROUTES.new, element: <h1>New session</h1> }] },
      { element: <PublicOnly />, children: [{ path: ROUTES.login, element: <h1>Log in</h1> }] },
      { path: ROUTES.session, element: <h1>Session</h1> },
      { path: ROUTES.verifyEmail, element: <h1>Verify</h1> },
      { path: ROUTES.authAction, element: <h1>Account</h1> },
      { path: ROUTES.sample, element: <h1>Sample</h1> },
    ],
  }]);
  render(
    <StrictMode>
      <QueryClientProvider client={new QueryClient()}>
        <AuthProvider service={service as AuthService}>
          <RouterProvider router={router} />
        </AuthProvider>
      </QueryClientProvider>
    </StrictMode>,
  );
  return {
    router,
    reportAuth: async (value: AuthUser | null) => act(() => { notify?.(value); }),
  };
}

describe("analytics navigation", () => {
  let router: Awaited<ReturnType<typeof mountApp>>["router"] | undefined;
  let listeners: ReturnType<typeof spyOnListeners>;

  beforeEach(() => {
    vi.resetModules();
    vi.useFakeTimers();
    vi.stubEnv("VITE_GA_MEASUREMENT_ID", ID);
    vi.stubGlobal("crypto", { subtle: { digest: vi.fn().mockResolvedValue(new Uint8Array(32).fill(1).buffer) } });
    vi.spyOn(document, "referrer", "get").mockReturnValue("https://example.test/secret?token=hidden");
    listeners = spyOnListeners();
  });

  afterEach(() => {
    cleanup();
    router?.dispose();
    router = undefined;
    for (const args of listeners.window.mock.calls.filter(([name]) => name === "storage")) window.removeEventListener(...args);
    for (const args of listeners.document.mock.calls.filter(([name]) => name === "click")) document.removeEventListener(...args);
    vi.restoreAllMocks();
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
    vi.useRealTimers();
    localStorage.clear();
    document.querySelectorAll(SCRIPT).forEach((script) => script.remove());
    delete window.dataLayer;
    delete window.gtag;
    delete window[`ga-disable-${ID}`];
  });

  it("waits for the auth guard on a home entry and attributes the first counted view once in StrictMode", async () => {
    const app = await mountApp("/?utm_source=a&ref=b&next=c");
    router = app.router;
    await settleNavigation();
    expect(commands()).toEqual([]);
    await app.reportAuth(null);
    expect(router.state.location.pathname).toBe(ROUTES.login);
    expect(router.state.location.search).toBe("?next=%2Fnew");
    await settleNavigation();

    const firstPage = {
      page_location: `${ORIGIN}/login?utm_source=a&ref=b`, page_path: "/login",
      page_title: "Log in · Onolys", page_referrer: "https://example.test",
    };
    expect(pageViews()).toEqual([firstPage]);
    expect(commands()).toContainEqual(["config", ID, expect.objectContaining({ ...firstPage, send_page_view: false })]);

    await act(() => app.router.navigate("/sessions/private-id?utm_id=3&ref=later&oobCode=secret#note"));
    await settleNavigation();
    expect(pageViews()).toEqual([firstPage, {
      page_location: `${ORIGIN}/sessions/:id?utm_id=3&ref=later`, page_path: "/sessions/:id",
      page_title: "Session · Onolys", page_referrer: "",
    }]);
    expect(JSON.stringify(commands())).not.toMatch(/private-id|secret|hidden|next=|#note/i);
  });

  it("ignores search and hash changes and cancels pending paths when a newer pathname commits", async () => {
    const app = await mountApp("/sample");
    router = app.router;
    await app.reportAuth(null);
    await settleNavigation();
    await act(() => app.router.navigate("/sample?utm_medium=changed#section"));
    await settleNavigation();
    await act(() => app.router.navigate("/sessions/cancelled"));
    await act(() => app.router.navigate("/AUTH/ACTION/?oobCode=secret&ref=private#hidden"));
    await settleNavigation();
    expect(pageViews().map(({ page_path }) => page_path)).toEqual(["/sample"]);
    expect(JSON.stringify(commands())).not.toMatch(/cancelled|auth\/action|secret|private|hidden/i);

    await act(() => app.router.navigate("/sample"));
    await settleNavigation();
    expect(pageViews().map(({ page_path }) => page_path)).toEqual(["/sample", "/sample"]);
  });

  it("counts once on re-enable in Settings and across tabs, and never duplicates default acceptance", async () => {
    const app = await mountApp("/sample");
    router = app.router;
    const { setConsent } = await import("@/app/analytics/consent");
    await app.reportAuth(null);
    await settleNavigation();
    act(() => setConsent("accepted", "banner"));
    await settleNavigation();
    expect(pageViews().map(({ page_path }) => page_path)).toEqual(["/sample"]);

    act(() => setConsent("declined", "settings"));
    await act(() => app.router.navigate("/sessions/private-id"));
    await settleNavigation();
    expect(pageViews()).toHaveLength(1);
    act(() => setConsent("accepted", "settings"));
    await settleNavigation();
    expect(pageViews().map(({ page_path }) => page_path)).toEqual(["/sample", "/sessions/:id"]);

    act(() => setConsent("declined", "settings"));
    act(() => {
      localStorage.setItem(ANALYTICS_CONSENT_KEY, "accepted");
      window.dispatchEvent(new StorageEvent("storage", { key: ANALYTICS_CONSENT_KEY, storageArea: localStorage }));
    });
    await settleNavigation();
    expect(pageViews().map(({ page_path }) => page_path)).toEqual(["/sample", "/sessions/:id", "/sessions/:id"]);
  });

  it("clears identity on sign-out and reports verification only on a same-account transition", async () => {
    const app = await mountApp("/verify-email");
    router = app.router;
    await app.reportAuth(user);
    await settleNavigation();
    await app.reportAuth({ ...user, uid: "another-account", emailVerified: true });
    await settleNavigation();
    expect(commands().filter(([command, name]) => command === "event" && name === "email_verified")).toHaveLength(0);

    await app.reportAuth(user);
    const verified = { ...user, emailVerified: true };
    await app.reportAuth(verified);
    await app.reportAuth({ ...verified });
    await settleNavigation();
    await app.reportAuth(null);

    expect(pageViews().map(({ page_path }) => page_path)).toEqual(["/verify-email"]);
    expect(commands().filter(([command, name]) => command === "event" && name === "email_verified")).toHaveLength(1);
    expect(commands()).toContainEqual(["set", { user_id: "01".repeat(32) }]);
    expect(commands().at(-1)).toEqual(["set", { user_id: null }]);
    expect(JSON.stringify(commands())).not.toMatch(/account-one|another-account/);
  });

  it("uses the home entry attribution if tracking starts after a saved decline", async () => {
    localStorage.setItem(ANALYTICS_CONSENT_KEY, "declined");
    const app = await mountApp("/?utm_campaign=launch&ref=home&next=private");
    router = app.router;
    await app.reportAuth(null);
    await settleNavigation();
    expect(document.querySelector(SCRIPT)).toBeNull();

    const { setConsent } = await import("@/app/analytics/consent");
    act(() => setConsent("accepted", "settings"));
    await settleNavigation();
    expect(pageViews()).toEqual([{
      page_location: `${ORIGIN}/login?utm_campaign=launch&ref=home`, page_path: "/login",
      page_title: "Log in · Onolys", page_referrer: "https://example.test",
    }]);
  });
});
