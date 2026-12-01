/** The product Hosting policy (eval derives its own from it in scripts/ci/hosting_release.py) must let the Firebase auth iframe load. */
import { describe, expect, it } from "vitest";
import { cspOf, readHosting } from "tests/helpers/csp";

describe("onolys/web/firebase.json", () => {
  it("frame-src allows the Firebase auth domain and Google sign-in", () => {
    for (const entry of readHosting()) {
      expect(cspOf(entry)["frame-src"]).toEqual(expect.arrayContaining(["https://*.firebaseapp.com", "https://accounts.google.com"]));
    }
  });
});

it("connect-src permits the signed GCS upload host", () => {
  for (const entry of readHosting()) expect(cspOf(entry)["connect-src"]).toContain("https://storage.googleapis.com");
});
