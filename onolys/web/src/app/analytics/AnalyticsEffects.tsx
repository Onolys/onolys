import { useEffect, useEffectEvent, useReducer, useRef } from "react";
import { useLocation } from "react-router";
import { useAuth } from "@ds/auth";
import { gaMeasurementId } from "../../config";
import { ANALYTICS_PAGE_SETTLE_MS } from "../../constants";
import { getConsent, subscribeConsentChanges } from "./consent";
import { getHomeEntryQuery, identifyAnalyticsUser, setAnalyticsPage, track, trackPageView } from "./index";

let hasCountedPage = false;

/** Retain home-entry campaign parameters that the redirects dropped. */
function firstPageQuery(search: string): string {
  const query = new URLSearchParams(search);
  const entry = new URLSearchParams(getHomeEntryQuery());
  for (const key of query.keys()) entry.delete(key);
  for (const [key, value] of entry) query.append(key, value);
  return query.toString();
}

/** Follow committed pathname and auth changes for manual page views and account events. */
export function AnalyticsEffects() {
  const { pathname, search } = useLocation();
  const { phase, user } = useAuth();
  const enabled = Boolean(gaMeasurementId());
  const authReady = phase !== "loading";
  const uid = user?.uid;
  const verified = phase === "verified";
  const previousAccount = useRef<{ uid: string | undefined; verified: boolean }>(undefined);

  const navigation = useRef({ pathname, counted: false });
  const [consentRevision, resumeCollection] = useReducer((revision: number) => revision + 1, 0);
  const readSearch = useEffectEvent(() => search);

  useEffect(() => {
    if (!enabled || !authReady) return;
    const previous = previousAccount.current;
    previousAccount.current = { uid, verified };
    identifyAnalyticsUser(uid);
    if (uid && verified && previous?.uid === uid && !previous.verified) {
      track("email_verified", {});
    }
  }, [authReady, enabled, uid, verified]);

  useEffect(() => {
    if (!enabled) return;
    return subscribeConsentChanges(({ previous, current }) => {
      if (current === "declined") navigation.current.counted = false;
      else if (previous === "declined") resumeCollection();
    });
  }, [enabled]);

  useEffect(() => {
    if (navigation.current.pathname !== pathname) navigation.current = { pathname, counted: false };
    if (!enabled || !authReady || navigation.current.counted) return;

    const routeSearch = readSearch();
    // Let auth guards finish replacing their transient locations before configuring the tag.
    const timer = window.setTimeout(() => {
      const pageSearch = hasCountedPage ? routeSearch : firstPageQuery(routeSearch);
      const referrer = hasCountedPage ? "" : document.referrer;
      if (getConsent() === "declined") {
        setAnalyticsPage(pathname, pageSearch, referrer);
      } else if (trackPageView(pathname, pageSearch, referrer)) {
        navigation.current.counted = true;
        hasCountedPage = true;
      }
    }, ANALYTICS_PAGE_SETTLE_MS);
    return () => window.clearTimeout(timer);
  }, [authReady, consentRevision, enabled, pathname]);

  return null;
}
