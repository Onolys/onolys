import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { apiBaseUrl } from "@/api/client";
import type { components } from "@/api/schema";
import { me, respond, usage } from "tests/helpers/api";
import { here, renderApp } from "tests/helpers/renderApp";
import { server } from "tests/helpers/server";

type Schemas = components["schemas"];
const BASE = apiBaseUrl();
const USER = { email: "rater@clinic.org", verified: true };
const SCENARIOS: Schemas["ScenarioList"] = {
  scenarios: [{ id: "sc_first", title: "First visit", summary: "A first visit", difficulty: "easy", language: "en-US", voice: "Kore" }],
  voices: ["Kore"],
};
const AT = "2026-01-01T00:00:00Z";
const main = () => within(screen.getByRole("main"));

/** Serves what the picker and the chooser read, with `/me` answered after `delayMs`. */
function serve(flags: Partial<Schemas["MeFlags"]>, delayMs = 0) {
  server.use(
    http.get(`${BASE}/me`, async () => {
      if (delayMs) await new Promise((r) => setTimeout(r, delayMs));
      return HttpResponse.json(me(flags));
    }),
    respond.usage(usage({ eval: { month: { used: 0, cap: 20, resets_at: AT } } })),
    http.get(`${BASE}/scenarios`, () => HttpResponse.json(SCENARIOS)),
  );
}

describe("RequireFlag on /interviews/new", () => {
  it("renders the picker when ai_interview is on", async () => {
    serve({ ai_interview: true });
    const { router } = await renderApp("/interviews/new", { user: USER });
    expect(await main().findByRole("radio", { name: /First visit/ })).toBeInTheDocument();
    expect(here(router)).toBe("/interviews/new");
  });

  it("waits for /me, then redirects to /new when ai_interview is off", async () => {
    serve({ ai_interview: false }, 50);
    const { router } = await renderApp("/interviews/new", { user: USER });
    expect(await screen.findByRole("status")).toHaveTextContent("Loading…");
    expect(here(router)).toBe("/interviews/new");
    expect(screen.queryByRole("radio")).toBeNull();
    await waitFor(() => expect(here(router)).toBe("/new"));
    expect(await main().findByRole("heading", { level: 2, name: "Code a recording" })).toBeInTheDocument();
    expect(main().queryByRole("heading", { level: 2, name: "Practise with an AI client" })).toBeNull();
  });

  it("does not gate /interviews/:id", async () => {
    serve({ ai_interview: false });
    server.use(
      http.get(`${BASE}/interviews/iv_old`, () =>
        HttpResponse.json({ status: 404, message: "x", request_id: "r", details: [{ code: "not_found", message: "x" }] }, { status: 404 }),
      ),
    );
    const { router } = await renderApp("/interviews/iv_old", { user: USER });
    expect(await main().findByRole("heading", { level: 1, name: "Interview" })).toBeInTheDocument();
    expect(await main().findByRole("link", { name: "Back to your sessions" })).toBeInTheDocument();
    expect(here(router)).toBe("/interviews/iv_old");
  });

  it("shows the plain message when a mid-session 403 feature_disabled answers /scenarios", async () => {
    serve({ ai_interview: true });
    server.use(
      http.get(`${BASE}/scenarios`, () =>
        HttpResponse.json({ status: 403, message: "private", request_id: "r", details: [{ code: "feature_disabled", message: "private" }] }, { status: 403 }),
      ),
    );
    await renderApp("/interviews/new", { user: USER });
    expect(await main().findByText("This feature isn't available for your account right now.")).toBeInTheDocument();
    expect(main().queryByText("private")).toBeNull();
  });
});

describe("RequireFlag on /sessions/new", () => {
  it("renders the upload page when coding_miti is on", async () => {
    serve({ coding_miti: true });
    const { router } = await renderApp("/sessions/new", { user: USER });
    expect(await main().findByRole("heading", { level: 1 })).toBeInTheDocument();
    expect(here(router)).toBe("/sessions/new");
  });

  it("waits for /me, then redirects to /new when coding_miti is off", async () => {
    serve({ coding_miti: false }, 50);
    const { router } = await renderApp("/sessions/new", { user: USER });
    expect(await screen.findByRole("status")).toHaveTextContent("Loading…");
    await waitFor(() => expect(here(router)).toBe("/new"));
    expect(await main().findByRole("heading", { level: 1, name: /Welcome/ })).toBeInTheDocument();
  });
});
