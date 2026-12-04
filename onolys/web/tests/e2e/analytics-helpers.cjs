const { expect } = require("@playwright/test");

const GA_ID = "G-E2EONLY";
const TAG_ENDPOINT = "https://www.googletagmanager.com/gtag/js";
const TAG_URL = `${TAG_ENDPOINT}?id=${GA_ID}`;
const analyticsBanner = (page) => page.getByRole("region", { name: "Analytics cookies" });
const analyticsScript = (page) => page.locator(`script[src^="${TAG_ENDPOINT}"]`);
const analyticsCookies = async (page) => (await page.context().cookies())
  .map(({ name }) => name).filter((name) => name.startsWith("_ga")).sort();

function isAnalyticsUrl(url) {
  return /(^|\.)(googletagmanager\.com|google-analytics\.com|analytics\.google\.com|stats\.g\.doubleclick\.net)$/.test(url.hostname)
    || (/(^|\.)google\.com$/.test(url.hostname) && url.pathname.endsWith("/collect"));
}

function observeAnalytics(page) {
  const requests = [];
  page.on("request", (request) => {
    if (isAnalyticsUrl(new URL(request.url()))) requests.push(request.url());
  });
  return requests;
}

async function expectNoAnalytics(page, requests) {
  await expect(analyticsScript(page)).toHaveCount(0);
  await expect(analyticsBanner(page)).toHaveCount(0);
  expect(await analyticsCookies(page)).toEqual([]);
  expect(requests).toEqual([]);
}

// This synthetic tag forwards every app event, so the stub cannot hide an app-side consent leak.
const STUB_TAG = `(() => {
  const layer = window.dataLayer;
  function collect([command, name, params]) {
    if (command !== "event") return;
    document.cookie = "_ga=fixture; Path=/";
    document.cookie = "_ga_fixture=fixture; Path=/";
    const { page_location: dl, ...rest } = params;
    const query = new URLSearchParams({ en: name, dl, ...rest });
    void fetch("https://region1.google-analytics.com/g/collect?" + query, {
      mode: "no-cors",
      referrerPolicy: "no-referrer",
    });
  }
  layer.forEach(collect);
  const push = layer.push.bind(layer);
  layer.push = (...commands) => {
    commands.forEach(collect);
    return push(...commands);
  };
})();`;

// Fulfill all analytics requests inside Playwright. The preview CSP still applies in Chromium.
async function stubAnalytics(page) {
  const requests = observeAnalytics(page);
  const events = [];
  await page.route(isAnalyticsUrl, async (route) => {
    const url = new URL(route.request().url());
    if (url.href === TAG_URL) {
      await route.fulfill({ contentType: "application/javascript", body: STUB_TAG });
      return;
    }
    if (url.pathname === "/g/collect") events.push(Object.fromEntries(url.searchParams));
    await route.fulfill({ status: 204 });
  });
  return { requests, events };
}

module.exports = {
  GA_ID, TAG_URL, analyticsBanner, analyticsCookies, analyticsScript, expectNoAnalytics, observeAnalytics, stubAnalytics,
};
