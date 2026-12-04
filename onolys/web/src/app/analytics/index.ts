import { gaMeasurementId } from "../../config";
import { ROUTES } from "../../constants";
import { initConsent, subscribeConsentChanges } from "./consent";
import { allowedQuery } from "./routeTemplate";
import { handleAnalyticsConsent, trackClick } from "./track";

export { identifyAnalyticsUser, setAnalyticsPage, track, trackPageView } from "./track";
export { reasonForError } from "./reasonForError";

let initialized = false;
let homeEntryQuery = "";

/** Read the approved campaign parameters recorded before the home route redirects. */
export function getHomeEntryQuery(): string {
  return homeEntryQuery;
}

/** Apply the saved consent and install one capture listener for opted-in click targets. */
export function initAnalytics(): void {
  if (initialized || !gaMeasurementId()) return;
  initialized = true;
  if (window.location.pathname === ROUTES.home) homeEntryQuery = allowedQuery(window.location.search);
  initConsent();
  subscribeConsentChanges(handleAnalyticsConsent);
  document.addEventListener("click", trackClick, true);
}
