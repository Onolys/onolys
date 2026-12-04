const { test, expect } = require("@playwright/test");
const { expectNoAnalytics, observeAnalytics } = require("./analytics-helpers.cjs");
const { FIX, openUpload, signUpVerified, expectReportTableLayout } = require("./helpers.cjs");
const { shotTo, watchCsp } = require("./csp-helpers.cjs");

test("stack build: signup, real session and sample have zero CSP violations @smoke", async ({ page }) => {
  const analytics = observeAnalytics(page);
  const csp = await watchCsp(page);
  await signUpVerified(page, "stack-csp@example.com");
  await openUpload(page);
  await page.getByLabel("Change goal").fill("Walk more");
  await page.locator("input[type=file]").setInputFiles(FIX("ten-min.mp3"));
  await page.getByRole("button", { name: "Start", exact: true }).click();
  await expect(page).toHaveURL(/\/sessions\/(?!new$)[^/]+$/);
  await page.getByRole("button", { name: "This is the clinician" }).first().click();
  await expect(page).toHaveURL(/\/sessions\/[^/]+\/reports\/1$/, { timeout: 60_000 });
  await expect(page.getByRole("button", { name: "Open coded transcript" })).toBeVisible();
  await expectReportTableLayout(page, false);
  expect(await csp.all()).toEqual([]);
  await shotTo(page, "session-report", csp);
  await page.goto("/sample");
  await expect(page.getByRole("button", { name: "Open coded transcript" })).toBeVisible();
  expect(await csp.all()).toEqual([]);

  await shotTo(page, "sample-report", csp);
  await expectNoAnalytics(page, analytics);

  // A positive control proves browser enforcement and the violation collector are active.
  await page.evaluate(() => {
    const style = document.createElement("style");
    style.textContent = "body { outline: 1px solid red }";
    document.head.appendChild(style);
  });
  await expect.poll(async () => (await csp.all()).join("\n")).toMatch(/style-src/);
});
