import { gaMeasurementId } from "../../config";
import type { EventName } from "./events";

export type AnalyticsPageContext = {
  page_location: string;
  page_path: string;
  page_title: string;
  page_referrer: string;
};

declare global {
  interface Window {
    dataLayer?: unknown[];
    gtag?: (...command: unknown[]) => void;
    [key: `ga-disable-${string}`]: boolean | undefined;
  }
}

let measurementId: string | undefined;
let allowed: boolean | undefined;
let pageContext: AnalyticsPageContext | undefined;
let configuredContext: AnalyticsPageContext | undefined;
let scriptFailed = false;

/** Invoke the Google tag without letting analytics errors interrupt the app. */
function command(...args: unknown[]): void {
  if (scriptFailed) return;
  try {
    window.gtag?.(...args);
  } catch {
    // The tag may be blocked or unavailable.
  }
}

/** Start Google Analytics only after permission and cleaned page metadata are both available. */
function loadTag(id: string, context: AnalyticsPageContext): void {
  const dataLayer = window.dataLayer ??= [];
  window.gtag = function () {
    // eslint-disable-next-line prefer-rest-params -- The Google tag snippet pushes arguments objects.
    dataLayer.push(arguments);
  };
  command("consent", "default", {
    analytics_storage: "granted",
    ad_storage: "denied",
    ad_user_data: "denied",
    ad_personalization: "denied",
  });
  command("js", new Date());
  command("config", id, {
    ...context,
    send_page_view: false,
    allow_google_signals: false,
    allow_ad_personalization_signals: false,
  });
  configuredContext = context;

  const script = document.createElement("script");
  script.src = `https://www.googletagmanager.com/gtag/js?id=${id}`;
  script.async = true;
  script.addEventListener("error", () => { scriptFailed = true; }, { once: true });
  document.head.append(script);
}

/** Keep automatic events on the latest cleaned page. Stream settings override global settings. */
function applyPageContext(): void {
  if (!measurementId || !pageContext || pageContext === configuredContext) return;
  if (!configuredContext) {
    loadTag(measurementId, pageContext);
    return;
  }
  command("set", pageContext);
  command("config", measurementId, { ...pageContext, update: true, send_page_view: false });
  configuredContext = pageContext;
}

/** Cache sanitized page metadata and make it available before the tag can collect anything. */
export function setAnalyticsPageContext(context: AnalyticsPageContext): void {
  if (
    pageContext?.page_location === context.page_location &&
    pageContext.page_path === context.page_path &&
    pageContext.page_title === context.page_title &&
    pageContext.page_referrer === context.page_referrer
  ) return;
  pageContext = { ...context };
  if (allowed) applyPageContext();
}

/** Expire Google Analytics cookies at the root path on the host and parent domains. */
function clearAnalyticsCookies(): void {
  try {
    const names = new Set(document.cookie.split(";").map((cookie) => cookie.trim().split("=")[0]));
    const labels = window.location.hostname.split(".");
    for (const name of names) {
      if (!name.startsWith("_ga")) continue;
      const expired = `${name}=; Max-Age=0; Path=/`;
      document.cookie = expired;
      document.cookie = `${expired}; Domain=${window.location.hostname}`;
      for (let index = 1; index < labels.length - 1; index += 1) {
        document.cookie = `${expired}; Domain=.${labels.slice(index).join(".")}`;
      }
    }
  } catch {
    // Cookie access can be blocked by the browser.
  }
}

/** Toggle collection synchronously, clearing the tag identity and cookies when consent is revoked. */
export function setAnalyticsAllowed(next: boolean): void {
  measurementId = gaMeasurementId();
  if (!measurementId || allowed === next) return;
  allowed = next;
  const disableKey = `ga-disable-${measurementId}` as const;
  if (!next) {
    window[disableKey] = true;
    if (configuredContext) {
      command("consent", "update", { analytics_storage: "denied" });
      command("set", { user_id: null });
    }
    clearAnalyticsCookies();
    return;
  }

  if (configuredContext) {
    // Apply any navigation that happened while declined before restoring collection.
    applyPageContext();
    window[disableKey] = false;
    command("consent", "update", { analytics_storage: "granted" });
  } else {
    window[disableKey] = false;
    applyPageContext();
  }
}

/** Set the pseudonymous identity or use the Google tag's explicit null sentinel to clear it. */
export function setAnalyticsUserId(userId?: string): void {
  if (allowed && configuredContext) command("set", { user_id: userId ?? null });
}

/** Forward an event whose parameters have already been sanitized by the analytics pipeline. */
export function sendAnalyticsEvent(name: EventName, params: Record<string, string>): void {
  if (allowed && configuredContext) command("event", name, params);
}
