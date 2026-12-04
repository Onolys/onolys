import { afterEach, describe, expect, it, vi } from "vitest";
import { appHosts, apiBaseUrlOverride, authEnvironment, firestoreConfig, gaMeasurementId } from "@/config";

afterEach(() => vi.unstubAllEnvs());

describe("appHosts", () => {
  it("is the auth domain plus the configured VITE_APP_HOSTS, trimmed and lowercased", () => {
    expect(appHosts({ VITE_APP_HOSTS: " Staging.Example , other.example", VITE_FIREBASE_AUTH_DOMAIN: "auth.example" })).toEqual([
      "auth.example",
      "staging.example",
      "other.example",
    ]);
  });

  it("falls back to the default app hosts when VITE_APP_HOSTS is unset or empty", () => {
    for (const v of [undefined, "", " , "]) {
      const hosts = appHosts({ VITE_APP_HOSTS: v, VITE_FIREBASE_AUTH_DOMAIN: "auth.example" });
      expect(new Set(hosts)).toEqual(new Set(["auth.example", "app.onolys.com", "onolys-app.web.app", "onolys-staging-app.web.app"]));
      expect(hosts).not.toContain("onolys-app-staging.web.app");
    }
    expect(appHosts({ VITE_APP_HOSTS: "x.example" })).not.toContain("app.onolys.com");
  });
});

describe("runtime environment", () => {
  it("re-reads API settings at each call", () => {
    vi.stubEnv("VITE_API_BASE_URL", "https://api.example/v1");
    expect(apiBaseUrlOverride()).toBe("https://api.example/v1");
    vi.stubEnv("VITE_API_BASE_URL", "");
    expect(apiBaseUrlOverride()).toBe("");
  });

  it("preserves optional Firestore and auth emulator settings", () => {
    vi.stubEnv("VITE_FIRESTORE_EMULATOR", "127.0.0.1:8080");
    vi.stubEnv("VITE_FIREBASE_AUTH_EMULATOR_URL", "http://127.0.0.1:9099");
    expect(firestoreConfig()).toEqual({ emulator: "127.0.0.1:8080" });
    expect(authEnvironment().VITE_FIREBASE_AUTH_EMULATOR_URL).toBe("http://127.0.0.1:9099");
    vi.stubEnv("VITE_FIRESTORE_EMULATOR", "");
    expect(firestoreConfig().emulator).toBe("");
  });
});

describe("gaMeasurementId", () => {
  it.each(["G-ABC123", "G-ABCDEF1234"])("accepts %s", (id) => {
    vi.stubEnv("VITE_GA_MEASUREMENT_ID", id);
    expect(gaMeasurementId()).toBe(id);
  });

  it.each(["UA-123456", "G-ABC12", "G-abc123", "G-ABC!23", "G-ABC123 ", "", undefined])(
    "returns undefined for %s",
    (id) => {
      vi.stubEnv("VITE_GA_MEASUREMENT_ID", id);
      expect(gaMeasurementId()).toBeUndefined();
    },
  );

  it("re-reads the measurement id at each call", () => {
    vi.stubEnv("VITE_GA_MEASUREMENT_ID", "G-ABC123");
    expect(gaMeasurementId()).toBe("G-ABC123");
    vi.stubEnv("VITE_GA_MEASUREMENT_ID", undefined);
    expect(gaMeasurementId()).toBeUndefined();
  });
});
