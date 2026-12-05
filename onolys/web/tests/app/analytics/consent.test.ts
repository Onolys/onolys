// @vitest-environment-options {"url":"https://app.onolys.com/"}
import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ANALYTICS_CONSENT_KEY } from "@/constants";

const ID = "G-EXAMPLE1";
const GA_SCRIPT = 'script[src^="https://www.googletagmanager.com/gtag/js"]';
const DISABLE_KEY = `ga-disable-${ID}`;
const page = {
  page_location: "https://app.onolys.com/sessions/:id?ref=example",
  page_path: "/sessions/:id",
  page_title: "Session",
  page_referrer: "https://example.com",
};
const tag = window;

function commands() {
  return tag.dataLayer?.map((entry) => Array.from(entry as IArguments));
}

function fromOtherTab(key: string | null, newValue: string | null, storageArea = localStorage) {
  window.dispatchEvent(new StorageEvent("storage", { key, newValue, storageArea }));
}

describe("analytics consent and tag loading", () => {
  let consent: typeof import("@/app/analytics/consent");
  let gtag: typeof import("@/app/analytics/gtag");
  let unsubscribe: (() => void) | undefined;

  beforeEach(async () => {
    vi.resetModules();
    vi.stubEnv("VITE_GA_MEASUREMENT_ID", ID);
    consent = await import("@/app/analytics/consent");
    gtag = await import("@/app/analytics/gtag");
  });

  afterEach(() => {
    unsubscribe?.();
    unsubscribe = undefined;
    vi.restoreAllMocks();
    vi.unstubAllEnvs();
    localStorage.clear();
    document.cookie = "onolys-test-cookie=; Max-Age=0; Path=/";
    document.querySelectorAll(GA_SCRIPT).forEach((script) => script.remove());
    delete tag.dataLayer;
    delete tag.gtag;
    delete tag[DISABLE_KEY];
  });

  it.each([undefined, "UA-INVALID"])("does not set up a tag without a valid id (%s)", (id) => {
    vi.stubEnv("VITE_GA_MEASUREMENT_ID", id);
    unsubscribe = consent.initConsent();
    gtag.setAnalyticsPageContext(page);
    consent.setConsent("accepted", "banner");
    gtag.sendAnalyticsEvent("login", { method: "google" });

    expect(document.querySelector(GA_SCRIPT)).toBeNull();
    expect(tag.dataLayer).toBeUndefined();
    expect(tag.gtag).toBeUndefined();
    expect(document.cookie).toBe("");
  });

  it("waits for cleaned page context before configuring a single tag with analytics-only consent", () => {
    unsubscribe = consent.initConsent();
    expect(consent.getConsent()).toBe("unanswered");
    expect(document.querySelector(GA_SCRIPT)).toBeNull();
    gtag.setAnalyticsPageContext(page);
    gtag.setAnalyticsPageContext({ ...page });

    expect(document.querySelectorAll(GA_SCRIPT)).toHaveLength(1);
    expect(document.querySelector<HTMLScriptElement>(GA_SCRIPT)?.src).toBe(
      `https://www.googletagmanager.com/gtag/js?id=${ID}`,
    );
    expect(tag.dataLayer?.map((entry) => Object.prototype.toString.call(entry))).toEqual([
      "[object Arguments]", "[object Arguments]", "[object Arguments]",
    ]);
    expect(commands()).toEqual([
      ["consent", "default", {
        analytics_storage: "granted",
        ad_storage: "denied",
        ad_user_data: "denied",
        ad_personalization: "denied",
      }],
      ["js", expect.any(Date)],
      ["config", ID, {
        ...page,
        send_page_view: false,
        allow_google_signals: false,
        allow_ad_personalization_signals: false,
      }],
    ]);

    const newPage = { ...page, page_referrer: "", page_title: "Sessions" };
    gtag.setAnalyticsPageContext(newPage);
    expect(commands()?.slice(-2)).toEqual([
      ["set", newPage],
      ["config", ID, { ...newPage, update: true, send_page_view: false }],
    ]);
  });

  it("honors a persisted decline before creating the tag and loads on Settings re-enable", () => {
    localStorage.setItem(ANALYTICS_CONSENT_KEY, "declined");
    gtag.setAnalyticsPageContext(page);
    expect(document.querySelector(GA_SCRIPT)).toBeNull();
    unsubscribe = consent.initConsent();
    expect(consent.getConsent()).toBe("declined");
    expect(tag[DISABLE_KEY]).toBe(true);
    expect(document.querySelector(GA_SCRIPT)).toBeNull();
    expect(tag.dataLayer).toBeUndefined();

    consent.setConsent("accepted", "settings");
    expect(tag[DISABLE_KEY]).toBe(false);
    expect(document.querySelectorAll(GA_SCRIPT)).toHaveLength(1);
    expect(localStorage.getItem(ANALYTICS_CONSENT_KEY)).toBe("accepted");
    gtag.sendAnalyticsEvent("login", { method: "google" });
    expect(commands()?.at(-1)).toEqual(["event", "login", { method: "google" }]);
  });

  it("revokes synchronously, clears identity and cookies, and resumes without a second tag", () => {
    document.cookie = "_ga=host-only; Path=/";
    document.cookie = "_ga_EXAMPLE1=domain; Domain=app.onolys.com; Path=/";
    document.cookie = "_ga_old=parent; Domain=.onolys.com; Path=/";
    document.cookie = "onolys-test-cookie=keep; Path=/";
    expect(document.cookie).toContain("_ga_old=parent");
    unsubscribe = consent.initConsent();
    gtag.setAnalyticsPageContext(page);
    gtag.setAnalyticsUserId("hashed-user-id");
    gtag.sendAnalyticsEvent("logout", {});

    consent.setConsent("declined", "banner");
    expect(tag[DISABLE_KEY]).toBe(true);
    expect(document.cookie).toBe("onolys-test-cookie=keep");
    expect(commands()?.slice(-2)).toEqual([
      ["consent", "update", { analytics_storage: "denied" }],
      ["set", { user_id: null }],
    ]);
    gtag.setAnalyticsUserId("late-hash");
    gtag.sendAnalyticsEvent("login", { method: "google" });
    expect(commands()?.filter(([name]) => name === "event")).toEqual([["event", "logout", {}]]);

    consent.setConsent("accepted", "settings");
    expect(tag[DISABLE_KEY]).toBe(false);
    expect(document.querySelectorAll(GA_SCRIPT)).toHaveLength(1);
    expect(commands()?.at(-1)).toEqual(["consent", "update", { analytics_storage: "granted" }]);
    gtag.sendAnalyticsEvent("login", { method: "google" });
    expect(commands()?.at(-1)).toEqual(["event", "login", { method: "google" }]);
  });

  it("starts from a stored acceptance without broadcasting another acceptance", () => {
    localStorage.setItem(ANALYTICS_CONSENT_KEY, "accepted");
    const listener = vi.fn();
    const stop = consent.subscribeConsentChanges(listener);
    unsubscribe = consent.initConsent();
    expect(consent.getConsent()).toBe("accepted");
    expect(listener).not.toHaveBeenCalled();
    stop();
  });

  it("uses the in-memory choice when access to browser storage throws", () => {
    vi.spyOn(window, "localStorage", "get").mockImplementation(() => {
      throw new DOMException("Storage blocked", "SecurityError");
    });
    unsubscribe = consent.initConsent();
    const { result } = renderHook(() => consent.useConsent());
    expect(result.current).toBe("unanswered");
    act(() => consent.setConsent("declined", "banner"));
    expect(result.current).toBe("declined");
    expect(consent.getConsent()).toBe("declined");
    act(() => consent.setConsent("accepted", "settings"));
    expect(result.current).toBe("accepted");
  });

  it("syncs localStorage changes from other tabs and reports the change source", () => {
    unsubscribe = consent.initConsent();
    gtag.setAnalyticsPageContext(page);
    const { result } = renderHook(() => consent.useConsent());
    const listener = vi.fn();
    const stop = consent.subscribeConsentChanges(listener);

    act(() => fromOtherTab(ANALYTICS_CONSENT_KEY, "declined", sessionStorage));
    expect(result.current).toBe("unanswered");
    localStorage.setItem(ANALYTICS_CONSENT_KEY, "declined");
    act(() => fromOtherTab(ANALYTICS_CONSENT_KEY, "declined"));
    expect(result.current).toBe("declined");
    expect(tag[DISABLE_KEY]).toBe(true);
    expect(listener).toHaveBeenLastCalledWith({
      previous: "unanswered", current: "declined", source: "storage",
    });

    act(() => consent.setConsent("accepted", "settings"));
    expect(result.current).toBe("accepted");
    expect(listener).toHaveBeenLastCalledWith({
      previous: "declined", current: "accepted", source: "settings",
    });
    localStorage.clear();
    act(() => fromOtherTab(null, null));
    expect(result.current).toBe("unanswered");
    stop();
  });
});
