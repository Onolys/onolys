/** The product Hosting policy must allow the services used by the app. */
import { describe, expect, it } from "vitest";
import { allowedBy, cspOf, readHosting } from "tests/helpers/csp";

describe("onolys/web/firebase.json", () => {
  it("frame-src allows the Firebase auth domain and Google sign-in", () => {
    for (const entry of readHosting()) {
      expect(cspOf(entry)["frame-src"]).toEqual(expect.arrayContaining(["https://*.firebaseapp.com", "https://accounts.google.com"]));
    }
  });

  it("allows Google Analytics requests in the directives that govern them", () => {
    const tagManager = "https://www.googletagmanager.com";
    const analyticsEndpoints = [
      "https://www.google-analytics.com/g/collect",
      "https://region1.google-analytics.com/g/collect",
      "https://region1.analytics.google.com/g/collect",
      "https://stats.g.doubleclick.net/g/collect",
    ];
    const urlsByDirective = {
      "script-src": [`${tagManager}/gtag/js`],
      "connect-src": [tagManager, ...analyticsEndpoints, "https://www.google.com"],
      "img-src": [tagManager, ...analyticsEndpoints],
    };

    for (const entry of readHosting()) {
      const policy = cspOf(entry);
      for (const [directive, urls] of Object.entries(urlsByDirective)) {
        for (const url of urls) {
          expect(allowedBy(policy[directive], url), `${directive} allows ${url}`).toBe(true);
        }
      }
    }
  });

  it("keeps unsafe CSP keywords out of every directive", () => {
    for (const entry of readHosting()) {
      const sources = Object.values(cspOf(entry)).flat();
      expect(sources).not.toContain("'unsafe-inline'");
      expect(sources).not.toContain("'unsafe-eval'");
    }
  });
});

it("connect-src permits the signed GCS upload host", () => {
  for (const entry of readHosting()) expect(cspOf(entry)["connect-src"]).toContain("https://storage.googleapis.com");
});
