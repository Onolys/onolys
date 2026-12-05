import { DEFAULT_APP_HOSTS } from "./constants";

/** Public support address for the footer, legal pages, and Settings account-removal requests. */
export const CONTACT_EMAIL: string = import.meta.env.VITE_CONTACT_EMAIL;

/**
 * Hosts (besides this origin) an email-action continue link may send the user back to: the Firebase auth domain plus the
 * comma-separated hostnames in `VITE_APP_HOSTS` (the three Onolys app hosts when that is unset or empty), lowercase.
 */
export function appHosts(env: Record<string, string | undefined> = import.meta.env): string[] {
  const configured = (env.VITE_APP_HOSTS ?? "").split(",").map((h) => h.trim().toLowerCase()).filter(Boolean);
  const extra = configured.length > 0 ? configured : DEFAULT_APP_HOSTS;
  return [...new Set([env.VITE_FIREBASE_AUTH_DOMAIN, ...extra].map((h) => (h ?? "").trim().toLowerCase()).filter(Boolean))];
}

/** Re-read the API override at each call, including settings changed with `vi.stubEnv`. */
export const /** Read the optional API endpoint from the current Vite environment. */ apiBaseUrlOverride = (): string | undefined => import.meta.env.VITE_API_BASE_URL;

/** Read the current Google Analytics measurement ID when it matches the GA4 format. */
export function gaMeasurementId(): string | undefined {
  const id = import.meta.env.VITE_GA_MEASUREMENT_ID;
  return typeof id === "string" && /^G-[A-Z0-9]{6,}$/.test(id) ? id : undefined;
}

/** Optional Firestore settings for the current environment. */
export function firestoreConfig(): { emulator: string | undefined } {
  return {
    emulator: import.meta.env.VITE_FIRESTORE_EMULATOR,
  };
}

/** Capture the default auth environment at service creation; callers may inject their own. */
export const /** Supply Firebase settings from Vite when the caller has no custom auth environment. */ authEnvironment = (): ImportMetaEnv => import.meta.env;

/** Build id; `api/buildInfo` captures it once when that module loads. */
export const /** Identify the deployed build by its SHA and label an unset SHA as “dev.” */ buildVersion = (): string => import.meta.env.VITE_BUILD_SHA || "dev";
