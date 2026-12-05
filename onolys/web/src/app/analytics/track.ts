import { gaMeasurementId } from "../../config";
import { ROUTES } from "../../constants";
import { titleForPath } from "../routeTitle";
import { getConsent, type ConsentChange } from "./consent";
import { CLICK_TARGETS, EVENTS, type EventName, type EventParams } from "./events";
import {
  sendAnalyticsEvent,
  setAnalyticsPageContext,
  setAnalyticsUserId,
  type AnalyticsPageContext,
} from "./gtag";
import { allowedQuery, routeTemplate } from "./routeTemplate";
import { hashAnalyticsUserId } from "./userId";

let queue = Promise.resolve();
let generation = 0;
let uid: string | undefined;
let pendingHash: Promise<string | undefined> | undefined;
let appliedHash: string | undefined;
let resolvePageContext: (() => void) | undefined;
const pageContextReady = new Promise<void>((resolve) => { resolvePageContext = resolve; });

/** Return a referrer's web origin without its path, query, credentials, or fragment. */
function referrerOrigin(referrer: string): string {
  try {
    const url = new URL(referrer);
    return url.protocol === "https:" || url.protocol === "http:" ? url.origin : "";
  } catch {
    return "";
  }
}

/** Build page fields only from a route template, fixed title, and the approved campaign query. */
function makePageContext(template: string, search: string, referrer: string): AnalyticsPageContext {
  return {
    page_location: window.location.origin + template + allowedQuery(search),
    page_path: template,
    page_title: titleForPath(template),
    page_referrer: referrerOrigin(referrer),
  };
}

/** Resolve router data for pages eligible for a manual page view. */
function navigablePage(pathname: string, search: string, referrer: string): AnalyticsPageContext | undefined {
  const template = routeTemplate(pathname);
  if (pathname === ROUTES.home || template === ROUTES.authAction) return undefined;
  return makePageContext(template, search, referrer);
}

/** Configure the tag with cleaned page fields and release work queued before the first page. */
function applyPageContext(page: AnalyticsPageContext): void {
  setAnalyticsPageContext(page);
  resolvePageContext?.();
  resolvePageContext = undefined;
}

/** Cache the cleaned route as soon as the router establishes the current page. */
export function setAnalyticsPage(pathname: string, search: string, referrer = ""): void {
  if (!gaMeasurementId()) return;
  const page = navigablePage(pathname, search, referrer);
  if (page) applyPageContext(page);
}

/** Discard work behind a consent or account boundary so it cannot reach a later session. */
function invalidateQueue(): void {
  generation += 1;
  queue = Promise.resolve();
  pendingHash = undefined;
  appliedHash = undefined;
}

/** Serialize sends behind page readiness and the current account hash. */
function enqueue(send?: () => void): void {
  const queuedGeneration = generation;
  queue = queue.then(async () => {
    await pageContextReady;
    if (queuedGeneration !== generation || getConsent() === "declined") return;
    const hashed = uid ? await (pendingHash ??= hashAnalyticsUserId(uid)) : undefined;
    if (queuedGeneration !== generation || getConsent() === "declined") return;
    if (hashed !== appliedHash) {
      setAnalyticsUserId(hashed);
      appliedHash = hashed;
    }
    send?.();
  }).catch(() => undefined);
}

/** Update the current account and clear any previous account immediately on sign-out or switch. */
export function identifyAnalyticsUser(accountId?: string): void {
  if (!gaMeasurementId()) return;
  const nextUid = accountId || undefined;
  if (uid === nextUid) return;
  if (uid) {
    invalidateQueue();
    setAnalyticsUserId();
  }
  uid = nextUid;
  if (uid && getConsent() !== "declined") enqueue();
}

/** Copy approved own parameter values without reading accessors or inherited properties. */
function sanitizeParams(name: EventName, data: unknown): Record<string, string> {
  const safe: Record<string, string> = {};
  if (typeof data !== "object" || data === null) return safe;
  for (const [key, values] of Object.entries<readonly string[]>(EVENTS[name])) {
    const value: unknown = Object.getOwnPropertyDescriptor(data, key)?.value;
    if (typeof value === "string" && values.includes(value)) safe[key] = value;
  }
  return safe;
}

/** Send an approved event with page fields derived independently of its parameters. */
export function track<Name extends EventName>(name: Name, params: EventParams<NoInfer<Name>>): void {
  if (!gaMeasurementId() || getConsent() === "declined") return;
  if (typeof name !== "string" || !Object.hasOwn(EVENTS, name)) return;

  if (name === "page_view") {
    trackPageView(window.location.pathname, window.location.search);
    return;
  }

  let safe: Record<string, string>;
  try {
    safe = sanitizeParams(name, params);
  } catch {
    return;
  }
  const { pathname, search } = window.location;
  const page = navigablePage(pathname, name === "app_error" ? "" : search, "")
    ?? makePageContext("/not-found", "", "");
  // Startup recovery can replace Layout before it sets a page context.
  if (name === "app_error" && resolvePageContext) {
    try {
      applyPageContext(page);
    } catch {
      return; // Analytics must never interrupt the recovery screen.
    }
  }
  const { page_location, page_title } = page;
  enqueue(() => sendAnalyticsEvent(name, { ...safe, page_location, page_title }));
}

/** Publish a router page view with the exact cleaned metadata also used to configure the tag. */
export function trackPageView(pathname: string, search: string, referrer = ""): boolean {
  if (!gaMeasurementId() || getConsent() === "declined") return false;
  const page = navigablePage(pathname, search, referrer);
  if (!page) return false;
  applyPageContext(page);
  enqueue(() => sendAnalyticsEvent("page_view", page));
  return true;
}

/** Invalidate pending collection on decline and record only acceptance performed in this tab. */
export function handleAnalyticsConsent({ previous, current, source }: ConsentChange): void {
  if (current === "declined") {
    invalidateQueue();
    return;
  }
  if (current === "accepted" && source !== "storage") {
    track("consent_accept", { source });
  } else if (previous === "declined" && uid) {
    enqueue();
  }
}

/** Find the closest annotated element and send only targets in the click catalogue. */
export function trackClick(event: MouseEvent): void {
  const target = event.target instanceof Element
    ? event.target.closest("[data-track]")?.getAttribute("data-track")
    : undefined;
  const allowedTarget = CLICK_TARGETS.find((value) => value === target);
  if (allowedTarget) track("ui_click", { target: allowedTarget });
}
