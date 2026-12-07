import { screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { apiBaseUrl } from "@/api/client";
import { RequireAccess } from "@/features/flags/RequireAccess";
import { me } from "tests/helpers/api";
import { here, renderApp } from "tests/helpers/renderApp";
import { server } from "tests/helpers/server";

const BASE = apiBaseUrl();
const USER = { email: "rater@clinic.org", verified: true };
const routes = [{ element: <RequireAccess />, children: [{ path: "/guarded", element: <main>secret page</main> }] }, { path: "*", element: <main>elsewhere</main> }];

function serveMe(flags: Parameters<typeof me>[0], delayMs = 0) {
  server.use(
    http.get(`${BASE}/me`, async () => {
      if (delayMs) await new Promise((r) => setTimeout(r, delayMs));
      return HttpResponse.json(me(flags));
    }),
  );
}

describe("RequireAccess", () => {
  it("shows a loading status while /me is pending, then the page when app_access is on", async () => {
    serveMe({ app_access: true }, 50);
    await renderApp("/guarded", { user: USER, routes });
    expect(await screen.findByRole("status")).toHaveTextContent("Loading…");
    expect(screen.queryByText("secret page")).toBeNull();
    expect(await screen.findByText("secret page")).toBeInTheDocument();
  });

  it("shows NoAccess in place when app_access is off", async () => {
    serveMe({ app_access: false });
    const { router } = await renderApp("/guarded", { user: USER, routes });
    expect(await screen.findByRole("heading", { level: 1, name: "No access yet" })).toBeInTheDocument();
    expect(screen.queryByText("secret page")).toBeNull();
    expect(here(router)).toBe("/guarded");
  });

  it("shows NoAccess when /me errors", async () => {
    server.use(http.get(`${BASE}/me`, () => HttpResponse.json({ message: "x" }, { status: 403 })));
    await renderApp("/guarded", { user: USER, routes });
    expect(await screen.findByRole("heading", { level: 1, name: "No access yet" })).toBeInTheDocument();
    expect(screen.queryByText("secret page")).toBeNull();
  });
});
