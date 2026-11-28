import { DEFAULT_APP_HOSTS, DEFAULT_CONTACT_EMAIL } from "./constants";

/**
 * Public contact address: footer, legal pages and Settings account-removal requests. `VITE_CONTACT_EMAIL`
 * overrides the default, which is the address the landing-page footer already shows.
 */
export const CONTACT_EMAIL: string = import.meta.env.VITE_CONTACT_EMAIL || DEFAULT_CONTACT_EMAIL;

/**
 * Build-time switch for every clinician-rating UI (`VITE_RATING_ENABLED`, absent = off). A function, not a
 * constant, so tests can `vi.stubEnv` it.
 */
export const ratingEnabled = (): boolean => import.meta.env.VITE_RATING_ENABLED === "true";

/**
 * Hosts (besides this origin) an email-action continue link may send the user back to: the Firebase auth domain plus the
 * comma-separated hostnames in `VITE_APP_HOSTS` (the three Onolys app hosts when that is unset or empty), lowercase.
 */
export function appHosts(env: Record<string, string | undefined> = import.meta.env): string[] {
  const configured = (env.VITE_APP_HOSTS ?? "").split(",").map((h) => h.trim().toLowerCase()).filter(Boolean);
  const extra = configured.length > 0 ? configured : DEFAULT_APP_HOSTS;
  return [...new Set([env.VITE_FIREBASE_AUTH_DOMAIN, ...extra].map((h) => (h ?? "").trim().toLowerCase()).filter(Boolean))];
}

/** Start the temporary mock backend only in mock builds; keep the literal switch beside its import. */
export async function enableMocking(): Promise<void> {
  if (import.meta.env.VITE_USE_MOCKS !== "true") return;
  const { startMockWorker } = await import("./mocks/browser");
  await startMockWorker();
}

/** Re-read runtime switches at each call, including settings changed with `vi.stubEnv`. */
export const mocksEnabled = (): boolean => import.meta.env.VITE_USE_MOCKS === "true";
export const apiBaseUrlOverride = (): string | undefined => import.meta.env.VITE_API_BASE_URL;

/** Optional Firestore settings for the current environment. */
export function firestoreConfig(): { database: string | undefined; emulator: string | undefined } {
  return {
    database: import.meta.env.VITE_FIRESTORE_DATABASE,
    emulator: import.meta.env.VITE_FIRESTORE_EMULATOR,
  };
}

/** Capture the default auth environment at service creation; callers may inject their own. */
export const authEnvironment = (): ImportMetaEnv => import.meta.env;

/** Build id; `api/buildInfo` captures it once when that module loads. */
export const buildVersion = (): string => import.meta.env.VITE_BUILD_SHA || "dev";
