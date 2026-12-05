// @vitest-environment-options {"url":"https://app.onolys.com/"}
import { webcrypto } from "node:crypto";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ANALYTICS_CONSENT_KEY } from "@/constants";

const ID = "G-EXAMPLE1";
const SCRIPT = 'script[src^="https://www.googletagmanager.com/gtag/js"]';
const LOCATION = "https://app.onolys.com/sessions/:id?ref=campaign";
const TITLE = "Session · Onolys";
const HASH = "417e04d22165123d9cccfa52619a9fe6d390934b20edfcda78166c96253b9993";

function commands() {
  return window.dataLayer?.map((entry) => Array.from(entry as IArguments)) ?? [];
}

function events() {
  return commands().filter(([command]) => command === "event");
}

function nextTurn() {
  return new Promise<void>((resolve) => setTimeout(resolve, 0));
}

function pendingDigest() {
  let resolve!: (value: ArrayBuffer) => void;
  const digest = new Promise<ArrayBuffer>((done) => { resolve = done; });
  return { digest, finish: () => resolve(new Uint8Array(32).fill(255).buffer) };
}

function spyOnListeners() {
  return {
    document: vi.spyOn(document, "addEventListener"),
    window: vi.spyOn(window, "addEventListener"),
  };
}

describe("analytics event tracking", () => {
  let analytics: typeof import("@/app/analytics");
  let consent: typeof import("@/app/analytics/consent");
  let listeners: ReturnType<typeof spyOnListeners>;

  beforeEach(async () => {
    vi.resetModules();
    vi.stubEnv("VITE_GA_MEASUREMENT_ID", ID);
    vi.stubGlobal("crypto", webcrypto);
    listeners = spyOnListeners();
    history.replaceState(null, "", "/sessions/private-id?ref=campaign&next=/private#notes");
    document.title = "Private session title";
    analytics = await import("@/app/analytics");
    consent = await import("@/app/analytics/consent");
  });

  afterEach(() => {
    for (const args of listeners.document.mock.calls) document.removeEventListener(...args);
    for (const args of listeners.window.mock.calls) window.removeEventListener(...args);
    vi.restoreAllMocks();
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
    localStorage.clear();
    document.body.replaceChildren();
    document.title = "";
    document.querySelectorAll(SCRIPT).forEach((script) => script.remove());
    delete window.dataLayer;
    delete window.gtag;
    delete window[`ga-disable-${ID}`];
  });

  it("drops unknown names, parameters, inherited keys and values outside the catalogue", async () => {
    analytics.initAnalytics();
    const unsafeTrack = analytics.track as (name: unknown, params: unknown) => void;
    unsafeTrack("toString", {});
    unsafeTrack("__proto__", {});
    unsafeTrack("constructor", {});
    unsafeTrack({ toString: () => "login" }, { method: "google" });
    unsafeTrack("login", Object.assign(Object.create({ method: "google" }), {
      email: "private@example.test",
      session_id: "private-id",
      page_location: "https://private.example.test/leak",
      page_title: "Private supplied title",
      constructor: "google",
    }));
    unsafeTrack("session_create", JSON.parse(
      '{"kind":"recording","outcome":"__proto__","reason":"constructor","__proto__":"private"}',
    ));
    const reason = vi.fn(() => "network");
    unsafeTrack("auth_error", Object.defineProperty({ step: "login" }, "reason", { get: reason }));

    await nextTurn();
    expect(commands()).toEqual([]);
    analytics.setAnalyticsPage(location.pathname, location.search);
    await nextTurn();
    expect(events()).toEqual([
      ["event", "login", { page_location: LOCATION, page_title: TITLE }],
      ["event", "session_create", { page_location: LOCATION, page_title: TITLE, kind: "recording" }],
      ["event", "auth_error", { page_location: LOCATION, page_title: TITLE, step: "login" }],
    ]);
    expect(reason).not.toHaveBeenCalled();
    expect(JSON.stringify(commands())).not.toMatch(/private|constructor|__proto__/i);
  });

  it("uses fixed page metadata for manual page views and neutral metadata on action URLs", async () => {
    analytics.initAnalytics();
    analytics.trackPageView(location.pathname, location.search, "https://example.test/secret?token=hidden");
    history.replaceState(null, "", "/AUTH/ACTION/?oobCode=secret&ref=private#hidden");
    analytics.trackPageView(location.pathname, location.search);
    analytics.track("email_verified", {});

    await nextTurn();
    expect(events()).toEqual([
      ["event", "page_view", {
        page_location: LOCATION, page_path: "/sessions/:id",
        page_title: TITLE, page_referrer: "https://example.test",
      }],
      ["event", "email_verified", {
        page_location: "https://app.onolys.com/not-found", page_title: "Page not found · Onolys",
      }],
    ]);
    expect(JSON.stringify(commands())).not.toMatch(/auth\/action|secret|hidden|private/i);
  });

  it.each([
    ["/sessions/private-id?ref=campaign&next=/private#notes", "render", "/sessions/:id", TITLE],
    ["/AUTH/ACTION/?oobCode=secret&ref=private", "route", "/not-found", "Page not found · Onolys"],
    ["/private/unknown?ref=private", "route", "/not-found", "Page not found · Onolys"],
  ] as const)("sends a startup crash at %s with safe page context and no page view", async (url, kind, path, title) => {
    history.replaceState(null, "", url);
    analytics.initAnalytics();
    analytics.track("app_error", { kind });

    await nextTurn();
    expect(events()).toEqual([["event", "app_error", {
      kind, page_location: `https://app.onolys.com${path}`, page_title: title,
    }]]);
    expect(JSON.stringify(commands())).not.toMatch(/auth\/action|secret|private/i);
  });

  it("does not configure the tag or send a startup crash when consent is declined", async () => {
    localStorage.setItem(ANALYTICS_CONSENT_KEY, "declined");
    analytics.initAnalytics();
    analytics.track("app_error", { kind: "render" });

    await nextTurn();
    expect(commands()).toEqual([]);
    expect(document.querySelector(SCRIPT)).toBeNull();
  });

  it("sets the known SHA-256 hash before events and clears it synchronously on sign-out", async () => {
    analytics.initAnalytics();
    analytics.identifyAnalyticsUser("account-42");
    analytics.track("login", { method: "google" });
    analytics.setAnalyticsPage(location.pathname, location.search);
    await vi.waitFor(() => expect(events()).toHaveLength(1));
    expect(commands().slice(-2)).toEqual([
      ["set", { user_id: HASH }],
      ["event", "login", { method: "google", page_location: LOCATION, page_title: TITLE }],
    ]);

    analytics.identifyAnalyticsUser(undefined);
    expect(commands().at(-1)).toEqual(["set", { user_id: null }]);
    expect(JSON.stringify(commands())).not.toContain("account-42");
    analytics.track("logout", {});
    await nextTurn();
    expect(events().map((entry) => entry[1])).toEqual(["login", "logout"]);
  });

  it.each(["missing", "rejecting"])("sends anonymously with %s SubtleCrypto", async (mode) => {
    vi.stubGlobal("crypto", mode === "missing" ? {} : {
      subtle: { digest: vi.fn().mockRejectedValue(new Error("Digest unavailable")) },
    });
    analytics.initAnalytics();
    analytics.setAnalyticsPage(location.pathname, location.search);
    analytics.identifyAnalyticsUser("account-42");
    analytics.track("login", { method: "email" });
    await nextTurn();
    expect(events().map((entry) => entry[1])).toEqual(["login"]);
    expect(JSON.stringify(commands())).not.toMatch(/account-42|user_id/);
  });

  it("does not allow queued work or a late hash to cross sign-out", async () => {
    const { digest, finish } = pendingDigest();
    const hash = vi.fn(() => digest);
    vi.stubGlobal("crypto", { subtle: { digest: hash } });
    analytics.initAnalytics();
    analytics.setAnalyticsPage(location.pathname, location.search);
    analytics.identifyAnalyticsUser("old-account");
    analytics.track("login", { method: "email" });
    await nextTurn();
    expect(hash).toHaveBeenCalledTimes(1);
    expect(events()).toEqual([]);

    analytics.identifyAnalyticsUser(undefined);
    analytics.track("logout", {});
    await nextTurn();
    expect(events().map((entry) => entry[1])).toEqual(["logout"]);
    finish();
    await nextTurn();
    expect(events().map((entry) => entry[1])).toEqual(["logout"]);
    expect(commands().filter(([command, params]) => command === "set" && Object.hasOwn(params, "user_id")))
      .toEqual([["set", { user_id: null }]]);
  });

  it("drops pending and declined events across revoke and re-enable, tagging only local acceptance", async () => {
    const { digest, finish } = pendingDigest();
    vi.stubGlobal("crypto", { subtle: { digest: vi.fn().mockReturnValueOnce(digest).mockResolvedValue(
      new Uint8Array(32).fill(1).buffer,
    ) } });
    analytics.initAnalytics();
    analytics.setAnalyticsPage(location.pathname, location.search);
    analytics.identifyAnalyticsUser("account-42");
    analytics.track("login", { method: "email" });
    await nextTurn();
    consent.setConsent("declined", "banner");
    analytics.track("sign_up", { method: "email" });
    consent.setConsent("accepted", "settings");
    await nextTurn();
    finish();
    await nextTurn();
    expect(events()).toEqual([
      ["event", "consent_accept", { source: "settings", page_location: LOCATION, page_title: TITLE }],
    ]);
    const acceptedIndex = commands().findIndex((entry) => entry[1] === "consent_accept");
    expect(commands()[acceptedIndex - 1]).toEqual(["set", { user_id: "01".repeat(32) }]);
    expect(JSON.stringify(commands())).not.toContain("ff".repeat(32));

    consent.setConsent("declined", "settings");
    localStorage.setItem(ANALYTICS_CONSENT_KEY, "accepted");
    window.dispatchEvent(new StorageEvent("storage", {
      key: ANALYTICS_CONSENT_KEY, newValue: "accepted", storageArea: localStorage,
    }));
    await nextTurn();
    expect(events()).toHaveLength(1);
  });

  it("captures one delegated click for a known closest target and ignores unknown targets", async () => {
    analytics.initAnalytics();
    analytics.initAnalytics();
    expect(listeners.document.mock.calls.filter(([name]) => name === "click"))
      .toEqual([["click", expect.any(Function), true]]);
    analytics.setAnalyticsPage(location.pathname, location.search);
    document.body.innerHTML = [
      '<button data-track="new_session"><span id="known">New</span></button>',
      '<button data-track="constructor"><span id="unknown">Unknown</span></button>',
    ].join("");
    document.querySelector("#known")?.addEventListener("click", (event) => event.stopPropagation());
    document.querySelector<HTMLElement>("#known")?.click();
    document.querySelector<HTMLElement>("#unknown")?.click();
    document.body.click();

    await nextTurn();
    expect(events()).toEqual([
      ["event", "ui_click", { target: "new_session", page_location: LOCATION, page_title: TITLE }],
    ]);
  });

  it("installs no tracking and sends nothing with an empty measurement id", async () => {
    vi.stubEnv("VITE_GA_MEASUREMENT_ID", "");
    analytics.initAnalytics();
    analytics.setAnalyticsPage(location.pathname, location.search);
    analytics.identifyAnalyticsUser("account-42");
    analytics.track("login", { method: "email" });
    analytics.trackPageView(location.pathname, location.search);

    await nextTurn();
    expect(document.querySelector(SCRIPT)).toBeNull();
    expect(window.dataLayer).toBeUndefined();
    expect(listeners.document.mock.calls.some(([name]) => name === "click")).toBe(false);
  });
});
