import { gaMeasurementId } from "../../config";
import { initConsent, subscribeConsentChanges } from "./consent";
import { handleAnalyticsConsent, trackClick } from "./track";

export { identifyAnalyticsUser, setAnalyticsPage, track, trackPageView } from "./track";

let initialized = false;

/** Apply the saved consent and install one capture listener for opted-in click targets. */
export function initAnalytics(): void {
  if (initialized || !gaMeasurementId()) return;
  initialized = true;
  initConsent();
  subscribeConsentChanges(handleAnalyticsConsent);
  document.addEventListener("click", trackClick, true);
}
