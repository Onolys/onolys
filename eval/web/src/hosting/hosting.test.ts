/** The product Hosting policy (eval derives its own from it in scripts/ci/hosting_release.py) must let the Firebase auth iframe load from the configured authDomain. */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { getConfig } from "../config";

interface Entry { headers?: { source: string; headers: { key: string; value: string }[] }[] }
const cfg = JSON.parse(readFileSync(resolve(import.meta.dirname, "../../../../onolys/web/firebase.json"), "utf8")) as { hosting: Entry | Entry[] };
const entries = Array.isArray(cfg.hosting) ? cfg.hosting : [cfg.hosting];

function csp(entry: Entry): Record<string, string[]> {
  const value = entry.headers?.find((h) => h.source === "**")?.headers.find((h) => h.key === "Content-Security-Policy")?.value;
  if (!value) throw new Error("no Content-Security-Policy header");
  const out: Record<string, string[]> = {};
  for (const part of value.split(";")) {
    const [name, ...sources] = part.trim().split(/\s+/);
    if (name) out[name] = sources;
  }
  return out;
}

describe("onolys/web/firebase.json", () => {
  it("frame-src allows the configured Firebase auth domain and Google sign-in", () => {
    expect(getConfig().firebase.authDomain).toMatch(/\.firebaseapp\.com$/);
    for (const entry of entries) {
      expect(csp(entry)["frame-src"]).toEqual(expect.arrayContaining(["https://*.firebaseapp.com", "https://accounts.google.com"]));
    }
  });
});

it("connect-src permits the signed GCS upload host", () => {
  for (const entry of entries) expect(csp(entry)["connect-src"]).toContain("https://storage.googleapis.com");
});
