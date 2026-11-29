const { test, expect } = require("@playwright/test");
const { signUpVerified } = require("./stack-helpers.cjs");
const { accountMenu } = require("./helpers.cjs");

test("fresh signup and real verification unlock API-backed Settings @smoke", async ({ page }) => {
  await signUpVerified(page);
  const usage = page.waitForResponse((response) => response.url().endsWith("/v1/usage") && response.ok());
  await accountMenu(page, "Settings");
  await usage;
  await expect(page.getByRole("region", { name: "Usage" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Account", exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Settings", exact: true })).toBeVisible();
});
