import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ConsentBanner } from "@/app/analytics/ConsentBanner";
import { initConsent, subscribeConsentChanges } from "@/app/analytics/consent";
import { ANALYTICS_CONSENT_KEY } from "@/constants";

const ID = "G-EXAMPLE1";
const banner = () => screen.queryByRole("region", { name: "Analytics cookies" });

function renderBanner() {
  return render(<MemoryRouter><ConsentBanner /></MemoryRouter>);
}

function refreshConsent() {
  act(() => {
    window.dispatchEvent(new StorageEvent("storage", { key: ANALYTICS_CONSENT_KEY, storageArea: localStorage }));
  });
}

describe("analytics consent banner", () => {
  let stop: () => void;

  beforeEach(() => {
    vi.stubEnv("VITE_GA_MEASUREMENT_ID", ID);
    stop = initConsent();
  });

  afterEach(() => {
    localStorage.removeItem(ANALYTICS_CONSENT_KEY);
    refreshConsent();
    stop();
    delete window[`ga-disable-${ID}`];
    vi.unstubAllEnvs();
  });

  it.each([undefined, "UA-INVALID"])("keeps the banner hidden without a valid id (%s)", (id) => {
    vi.stubEnv("VITE_GA_MEASUREMENT_ID", id);
    renderBanner();
    expect(banner()).toBeNull();
  });

  it.each(["accepted", "declined"])("keeps the banner hidden after a saved choice of %s", (choice) => {
    localStorage.setItem(ANALYTICS_CONSENT_KEY, choice);
    refreshConsent();
    renderBanner();
    expect(banner()).toBeNull();
  });

  it("provides a named region with keyboard controls without moving existing focus", async () => {
    const user = userEvent.setup();
    render(<button type="button">Existing control</button>);
    screen.getByRole("button", { name: "Existing control" }).focus();
    renderBanner();

    expect(screen.getByRole("button", { name: "Existing control" })).toHaveFocus();
    const region = within(screen.getByRole("region", { name: "Analytics cookies" }));
    await user.tab();
    const privacy = region.getByRole("link", { name: "Privacy policy" });
    expect(privacy).toHaveFocus();
    expect(privacy).toHaveAttribute("href", "/privacy");
    await user.tab();
    expect(region.getByRole("button", { name: "Decline" })).toHaveFocus();
    await user.tab();
    expect(region.getByRole("button", { name: "Accept" })).toHaveFocus();
  });

  it.each([["Accept", "accepted"], ["Decline", "declined"]])("saves %s and dismisses the banner", async (label, choice) => {
    const user = userEvent.setup();
    const change = vi.fn();
    const unsubscribe = subscribeConsentChanges(change);
    try {
      renderBanner();
      await user.click(screen.getByRole("button", { name: label }));
      expect(localStorage.getItem(ANALYTICS_CONSENT_KEY)).toBe(choice);
      expect(change).toHaveBeenCalledWith({ previous: "unanswered", current: choice, source: "banner" });
      expect(banner()).toBeNull();
    } finally {
      unsubscribe();
    }
  });
});
