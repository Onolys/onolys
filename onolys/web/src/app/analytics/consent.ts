import { useSyncExternalStore } from "react";
import { ANALYTICS_CONSENT_KEY } from "../../constants";
import { setAnalyticsAllowed } from "./gtag";

export type Consent = "accepted" | "declined" | "unanswered";
export type ConsentSource = "banner" | "settings";
export type ConsentChange = {
  previous: Consent;
  current: Consent;
  source: ConsentSource | "storage";
};

const listeners = new Set<(change: ConsentChange) => void>();
let choice: Consent | undefined;

/** Treat missing and unrecognized preferences as an unanswered banner. */
function parseConsent(value: string | null): Consent {
  return value === "accepted" || value === "declined" ? value : "unanswered";
}

/** Load the saved choice once and keep it available even when storage is blocked. */
export function getConsent(): Consent {
  if (choice === undefined) {
    try {
      choice = parseConsent(window.localStorage.getItem(ANALYTICS_CONSENT_KEY));
    } catch {
      choice = "unanswered";
    }
  }
  return choice;
}

/** Apply the tag permissions before notifying analytics observers or rendering the new choice. */
function applyConsent(current: Consent, source: ConsentChange["source"]): void {
  const previous = getConsent();
  if (previous === current) return;
  choice = current;
  setAnalyticsAllowed(current !== "declined");
  listeners.forEach((listener) => listener({ previous, current, source }));
}

/** Refresh from local storage, using the current value in case newer writes overtook this event. */
function onStorage(event: StorageEvent): void {
  if (event.key !== ANALYTICS_CONSENT_KEY && event.key !== null) return;
  let current: Consent;
  try {
    const storage = window.localStorage;
    if (event.storageArea !== storage) return;
    current = parseConsent(storage.getItem(ANALYTICS_CONSENT_KEY));
  } catch {
    return;
  }
  applyConsent(current, "storage");
}

/** Apply the boot choice and listen for changes from other tabs. */
export function initConsent(): () => void {
  setAnalyticsAllowed(getConsent() !== "declined");
  window.addEventListener("storage", onStorage);
  return () => window.removeEventListener("storage", onStorage);
}

/** Save a banner or Settings choice and apply it even if the storage write fails. */
export function setConsent(current: Exclude<Consent, "unanswered">, source: ConsentSource): void {
  const previous = getConsent();
  if (previous === current) return;
  try {
    window.localStorage.setItem(ANALYTICS_CONSENT_KEY, current);
  } catch {
    // applyConsent keeps this choice in memory for the rest of the tab's lifetime.
  }
  applyConsent(current, source);
}

/** Observe actual consent transitions, including their source and the previous choice. */
export function subscribeConsentChanges(listener: (change: ConsentChange) => void): () => void {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

/** Render from the same preference used to gate the tag. */
export function useConsent(): Consent {
  return useSyncExternalStore(subscribeConsentChanges, getConsent, () => "unanswered");
}
