import { server } from "tests/helpers/server";
import { cleanup, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderApp } from "../helpers/renderApp";
import { http, HttpResponse } from "msw";
import type { components } from "@/api/schema";
import { apiBaseUrl } from "@/api/client";
import { respond, uploadLimits, usage } from "tests/helpers/api";
import { statusSource } from "tests/helpers/statusSource";

const EMPTY_SESSIONS = { items: [] } satisfies components["schemas"]["SessionList"];
const NOT_FOUND = {
  status: 404, message: "Not found", details: [{ code: "not_found", message: "Not found" }],
} satisfies components["schemas"]["ErrorResponse"];

const VERIFIED = { email: "a@clinic.org", verified: true };

const table: Array<[string, string]> = [
  ["/sample", "Sample report"],
  ["/new", "Welcome a"],
  ["/sessions", "Sessions"],
  ["/sessions/new", "New session"],
  ["/sessions/abc123", "Session"],
  ["/sessions/abc123/reports/2", "Report"],
  ["/settings", "Settings"],
];

const authPages: Array<[string, string]> = [
  ["/signup", "Sign up"],
  ["/login", "Log in"],
  ["/forgot-password", "Reset your password"],
];

describe("route table", () => {
  it.each(table)("%s renders its placeholder h1 for a verified user", async (path, heading) => {
    if (path === "/new" || path === "/settings") server.use(respond.usage(usage()));
    if (path === "/sessions") server.use(http.get(`${apiBaseUrl()}/sessions`, () => HttpResponse.json(EMPTY_SESSIONS)));
    if (path === "/sessions/new") server.use(respond.usage(usage()), respond.uploadLimits(uploadLimits()));
    if (path === "/sessions/abc123") {
      statusSource.remove("abc123");
      server.use(http.get(`${apiBaseUrl()}/sessions/abc123`, () => HttpResponse.json(NOT_FOUND, { status: 404 })));
    }
    if (path === "/sessions/abc123/reports/2") {
      server.use(
        http.get(`${apiBaseUrl()}/sessions/abc123/reports/2`, () => HttpResponse.json(NOT_FOUND, { status: 404 })),
        http.get(`${apiBaseUrl()}/sessions/abc123/transcript`, () => HttpResponse.json(NOT_FOUND, { status: 404 })),
      );
    }
    const { queryClient } = await renderApp(path, { user: VERIFIED });
    expect(await screen.findByRole("heading", { level: 1, name: heading })).toBeInTheDocument();
    await waitFor(() => expect(queryClient.isFetching()).toBe(0));
  });

  it.each(authPages)("%s renders its h1 when signed out", async (path, heading) => {
    await renderApp(path);
    expect(await screen.findByRole("heading", { level: 1, name: heading })).toBeInTheDocument();
  });

  it("/verify-email renders for a signed-in unverified user", async () => {
    await renderApp("/verify-email", { user: { email: "a@clinic.org", verified: false } });
    expect(await screen.findByRole("heading", { level: 1, name: "Verify your email" })).toBeInTheDocument();
  });

  it("/auth/action renders signed out, signed-in unverified and signed-in verified without redirect", async () => {
    const path = "/auth/action?mode=verifyEmail&oobCode=abc";
    for (const user of [undefined, { email: "a@clinic.org", verified: false }, VERIFIED]) {
      const { router } = await renderApp(path, user ? { user } : {});
      // A verified user's page swaps to "Already verified" once auth state loads; accept either, and don't hold the element across the swap.
      await screen.findByRole("heading", { level: 1, name: /^(Verify your email|Already verified)$/ });
      expect(router.state.location.pathname).toBe("/auth/action");
      cleanup();
    }
  });

  it("has banner, nav, main and contentinfo landmarks", async () => {
    server.use(http.get(`${apiBaseUrl()}/sessions`, () => HttpResponse.json(EMPTY_SESSIONS)));
    const { queryClient } = await renderApp("/sessions", { user: VERIFIED });
    await screen.findByRole("heading", { level: 1, name: "Sessions" });
    expect(screen.getByRole("banner")).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Main" })).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Footer" })).toBeInTheDocument();
    expect(screen.getByRole("main")).toBeInTheDocument();
    expect(screen.getByRole("contentinfo")).toBeInTheDocument();
    await waitFor(() => expect(queryClient.isFetching()).toBe(0));
  });

  it("/ redirects a verified user to /new", async () => {
    server.use(respond.usage(usage()));
    const { router, queryClient } = await renderApp("/", { user: VERIFIED });
    expect(await screen.findByRole("heading", { level: 1, name: "Welcome a" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/new");
    await waitFor(() => expect(queryClient.isFetching()).toBe(0));
  });

  it("shows a not-found page for unknown paths", async () => {
    await renderApp("/nope/nothing");
    expect(await screen.findByRole("heading", { level: 1, name: "Page not found" })).toBeInTheDocument();
  });

  it("serves the sample at /sample only; the old /sample-report path is not found", async () => {
    await renderApp("/sample");
    expect(await screen.findByRole("heading", { level: 1, name: "Sample report" })).toBeInTheDocument();
    cleanup();
    await renderApp("/sample-report");
    expect(await screen.findByRole("heading", { level: 1, name: "Page not found" })).toBeInTheDocument();
  });
});
