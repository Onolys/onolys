const { test, expect } = require("@playwright/test");
const {
  GA_ID, TAG_URL, analyticsBanner, analyticsCookies, analyticsScript, stubAnalytics,
} = require("./analytics-helpers.cjs");
const { watchCsp } = require("./csp-helpers.cjs");
const { accountMenu, confirmSpeaker, expectReport, signUpVerified, uploadSession } = require("./helpers.cjs");

test("acceptance survives reload and a real report sends only a templated location", async ({ page }) => {
  const csp = await watchCsp(page);
  const ga = await stubAnalytics(page);
  await signUpVerified(page, "analytics-report@example.com");
  await expect(analyticsBanner(page)).toBeVisible();
  await expect(analyticsScript(page)).toHaveAttribute("src", TAG_URL);
  await analyticsBanner(page).getByRole("button", { name: "Accept", exact: true }).click();
  await expect(analyticsBanner(page)).toHaveCount(0);
  await expect.poll(() => ga.events).toContainEqual(expect.objectContaining({ en: "consent_accept", source: "banner" }));

  const beforeReload = ga.events.length;
  await page.reload();
  await expect(page.getByRole("heading", { name: /^Welcome/ })).toBeVisible();
  await expect(analyticsBanner(page)).toHaveCount(0);
  await expect.poll(() => ga.events.slice(beforeReload)).toContainEqual(expect.objectContaining({ en: "page_view" }));

  const title = "Synthetic private session title";
  const sid = await uploadSession(page, { title });
  await confirmSpeaker(page);
  await expectReport(page, sid);
  await page.goto(`/sessions/${sid}/reports/1?next=${sid}&oobCode=synthetic-secret&utm_source=nightly&ref=fixture`);
  await expect(page.getByRole("region", { name: "At a glance" })).toContainText("Cultivating Change Talk");
  const template = "/sessions/:id/reports/:version";
  const location = `${new URL(page.url()).origin}${template}?utm_source=nightly&ref=fixture`;
  await expect.poll(() => ga.events).toContainEqual(expect.objectContaining({
    en: "page_view", dl: location, page_path: template,
  }));
  const allEvents = JSON.stringify(ga.events);
  for (const privateValue of [sid, title, "synthetic-secret"]) expect(allEvents).not.toContain(privateValue);
  expect(await csp.all()).toEqual([]);
});

test("decline survives reload and Settings can restore and revoke collection", async ({ page }) => {
  const csp = await watchCsp(page);
  const ga = await stubAnalytics(page);
  await page.goto("/login");
  const banner = analyticsBanner(page);
  await expect(banner).toBeVisible();
  await expect.poll(() => ga.events).toContainEqual(expect.objectContaining({ en: "page_view" }));
  await expect.poll(() => analyticsCookies(page)).toEqual(["_ga", "_ga_fixture"]);
  await banner.getByRole("button", { name: "Decline", exact: true }).click();
  await expect(banner).toHaveCount(0);
  await expect.poll(() => analyticsCookies(page)).toEqual([]);
  expect(await page.evaluate((id) => window[`ga-disable-${id}`], GA_ID)).toBe(true);

  const requestsBeforeReload = ga.requests.length;
  await page.reload();
  await expect(page.getByRole("button", { name: "Log in", exact: true })).toBeVisible();
  await expect(banner).toHaveCount(0);
  await signUpVerified(page, "analytics-consent@example.com");
  await accountMenu(page, "Settings");
  const toggle = page.getByRole("switch", { name: "Google Analytics", exact: true });
  await expect(toggle).not.toBeChecked();
  await expect(analyticsScript(page)).toHaveCount(0);
  expect(ga.requests).toHaveLength(requestsBeforeReload);
  expect(await analyticsCookies(page)).toEqual([]);

  await toggle.click();
  await expect(toggle).toBeChecked();
  expect(await page.evaluate((id) => window[`ga-disable-${id}`], GA_ID)).toBe(false);
  await expect.poll(() => ga.events).toContainEqual(expect.objectContaining({ en: "consent_accept", source: "settings" }));
  await expect.poll(() => ga.events).toContainEqual(expect.objectContaining({
    en: "page_view", dl: `${new URL(page.url()).origin}/settings`,
  }));
  await expect.poll(() => analyticsCookies(page)).toEqual(["_ga", "_ga_fixture"]);

  await toggle.click();
  await expect(toggle).not.toBeChecked();
  await expect.poll(() => analyticsCookies(page)).toEqual([]);
  const count = ga.events.length;
  await page.getByRole("contentinfo").getByRole("link", { name: "Privacy", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Privacy Policy", exact: true })).toBeVisible();
  await accountMenu(page, "Settings");
  await expect(toggle).not.toBeChecked();
  expect(await page.evaluate((id) => window[`ga-disable-${id}`], GA_ID)).toBe(true);
  expect(ga.events).toHaveLength(count);
  expect(await analyticsCookies(page)).toEqual([]);
  expect(await csp.all()).toEqual([]);
});
