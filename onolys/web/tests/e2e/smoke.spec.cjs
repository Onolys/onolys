const { test, expect } = require("@playwright/test");
const { expectNoAnalytics, observeAnalytics } = require("./analytics-helpers.cjs");
const { accountMenu, shot, signUpVerified } = require("./helpers.cjs");

test("fresh signup and real verification unlock API-backed Settings @smoke", async ({ page }) => {
  const analytics = observeAnalytics(page);
  await signUpVerified(page);
  const usage = page.waitForResponse((response) => response.url().endsWith("/v1/usage") && response.ok());
  await accountMenu(page, "Settings");
  await usage;
  await expect(page.getByRole("region", { name: "Usage" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Account", exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Settings", exact: true })).toBeVisible();
  await expectNoAnalytics(page, analytics);
  await shot(page, "settings");
});
