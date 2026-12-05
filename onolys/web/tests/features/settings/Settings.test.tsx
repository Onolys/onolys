import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";
import { renderApp } from "tests/helpers/renderApp";
import { server } from "tests/helpers/server";
import { respond, usage } from "tests/helpers/api";
import type { components } from "@/api/schema";
import { initConsent, subscribeConsentChanges } from "@/app/analytics/consent";
import { ANALYTICS_CONSENT_KEY } from "@/constants";

const USER = { email: "rater@clinic.org", verified: true };
const main = () => within(screen.getByRole("main"));

describe("settings: usage failure (I2)", () => {
  it("shows an error with Retry, not 'Loading…' forever, then recovers", async () => {
    const user = userEvent.setup();
    const failure = {
      schema_version: "0.0.1", status: 500, message: "boom", request_id: "req_u",
      details: [{ code: "internal_error", message: "boom" }],
    } satisfies components["schemas"]["ErrorResponse"];
    server.use(
      // The query retries once before showing Retry; the button then gets the success response.
      http.get("*/v1/usage", () => HttpResponse.json(failure, { status: 500 }), { once: true }),
      http.get("*/v1/usage", () => HttpResponse.json(failure, { status: 500 }), { once: true }),
      respond.usage(usage()),
    );
    await renderApp("/settings", { user: USER });
    const retry = await main().findByRole("button", { name: "Retry" }, { timeout: 4000 });
    expect(main().queryByText("Loading…")).toBeNull();
    await user.click(retry);
    expect(await main().findByText(/Coding runs:/)).toBeInTheDocument();
    expect(main().queryByRole("button", { name: "Retry" })).toBeNull();
  });
});

describe("settings", () => {
  it("shows usage and account-removal information without sign out", async () => {
    server.use(respond.usage(usage({ eval: { month: { used: 0, cap: 20, resets_at: "2026-01-01T00:00:00.000Z" } } })));
    await renderApp("/settings", { user: USER });
    expect(await main().findByText("20 of 20 left this month")).toBeInTheDocument();
    expect(main().getByText("5 of 5 left this month")).toBeInTheDocument();
    expect(main().getByText(/account removal/i)).toBeInTheDocument();
    expect(main().getByRole("link", { name: "support@example.test" })).toHaveAttribute("href", "mailto:support@example.test");
    expect(main().getByText(/deleting a session removes/i)).toBeInTheDocument();
    expect(main().queryByRole("button", { name: "Sign out" })).toBeNull();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });

  it("omits analytics preferences when analytics is unavailable", async () => {
    vi.stubEnv("VITE_GA_MEASUREMENT_ID", undefined);
    try {
      server.use(respond.usage(usage()));
      await renderApp("/settings", { user: USER });
      await main().findByRole("heading", { name: "Settings" });
      expect(main().queryByRole("region", { name: "Privacy" })).toBeNull();
      expect(main().queryByRole("switch")).toBeNull();
    } finally {
      vi.unstubAllEnvs();
    }
  });

  it("reflects the banner choice and changes the saved preference with the inline switch", async () => {
    const user = userEvent.setup();
    const id = "G-EXAMPLE1";
    vi.stubEnv("VITE_GA_MEASUREMENT_ID", id);
    const stop = initConsent();
    const change = vi.fn();
    const unsubscribe = subscribeConsentChanges(change);
    try {
      server.use(respond.usage(usage()));
      await renderApp("/settings", { user: USER });
      const privacy = within(await main().findByRole("region", { name: "Privacy" }));
      const toggle = privacy.getByRole("switch", { name: "Google Analytics" });
      expect(toggle).toBeChecked();
      expect(privacy.getByRole("status")).toHaveTextContent("Analytics is on.");

      await user.click(within(screen.getByRole("region", { name: "Analytics cookies" })).getByRole("button", { name: "Decline" }));
      expect(toggle).not.toBeChecked();
      expect(privacy.getByRole("status")).toHaveTextContent("Analytics is off.");

      toggle.focus();
      await user.keyboard("[Space]");
      expect(toggle).toBeChecked();
      expect(privacy.getByRole("status")).toHaveTextContent("Analytics is on.");
      expect(localStorage.getItem(ANALYTICS_CONSENT_KEY)).toBe("accepted");
      expect(change).toHaveBeenLastCalledWith({ previous: "declined", current: "accepted", source: "settings" });

      await user.click(toggle);
      expect(toggle).not.toBeChecked();
      expect(localStorage.getItem(ANALYTICS_CONSENT_KEY)).toBe("declined");
      expect(change).toHaveBeenLastCalledWith({ previous: "accepted", current: "declined", source: "settings" });
      expect(screen.queryByRole("dialog")).toBeNull();
    } finally {
      unsubscribe();
      localStorage.removeItem(ANALYTICS_CONSENT_KEY);
      act(() => {
        window.dispatchEvent(new StorageEvent("storage", { key: ANALYTICS_CONSENT_KEY, storageArea: localStorage }));
      });
      stop();
      delete window[`ga-disable-${id}`];
      vi.unstubAllEnvs();
    }
  });

  it("keeps sign out in the avatar menu and clears the query cache", async () => {
    const user = userEvent.setup();
    server.use(respond.usage(usage({ eval: { month: { used: 0, cap: 20, resets_at: "2026-01-01T00:00:00.000Z" } } })));
    const { router, queryClient } = await renderApp("/settings", { user: USER });
    await main().findByText("20 of 20 left this month");
    expect(queryClient.getQueryCache().getAll().length).toBeGreaterThan(0);
    await user.click(screen.getByRole("button", { name: "Account menu" }));
    await user.click(screen.getByRole("menuitem", { name: "Sign out" }));
    await waitFor(() => expect(router.state.location.pathname + router.state.location.search).toBe("/login"));
    expect(queryClient.getQueryCache().getAll()).toHaveLength(0);
  });
});
