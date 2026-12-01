const { test, expect, devices } = require("@playwright/test");
const { signUp, spa, openUpload, hasHScroll, accountMenu } = require("./helpers.cjs");
const { verifyEmail, observeApi, uploadSession, confirmSpeaker, expectReport, expectReportTableLayout } = require("./helpers.cjs");

async function shot(page, name) {
  if (process.env.E2E_SHOTS !== "1") return;
  await page.screenshot({ path: test.info().outputPath(`${name}.png`) });
}

// eslint-disable-next-line @typescript-eslint/no-unused-vars
const { defaultBrowserType, ...iphone } = devices["iPhone 13"]; // keep viewport/touch coverage across the nightly browser matrix
test.use({ ...iphone, isMobile: process.env.E2E_BROWSER !== "firefox", deviceScaleFactor: 1 });

const PUBLIC = ["/login", "/signup", "/sample", "/nope", "/auth/action?mode=resetPassword&oobCode=x"];

test.describe("mobile (iPhone 13 viewport)", () => {
  for (const r of PUBLIC) {
    test(`signed-out ${r}: no horizontal scroll`, async ({ page }) => {
      await page.goto(r);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await shot(page, `m-${r.replace(/[^a-z0-9]/gi, "_")}`);
      expect(await hasHScroll(page)).toBe(false);
    });
  }

  test("header nav fits in at most two rows on a phone", async ({ page }) => {
    await page.goto("/login");
    await expect(page.locator("header")).toBeVisible();
    const box = await page.locator("header").boundingBox();
    expect(box.height).toBeLessThan(130);
  });

  test("verify-email, dashboard, new session, session, report, settings, interview: no horizontal scroll @smoke", async ({ page }) => {
    observeApi(page);
    const verification = page.waitForResponse((response) =>
      response.request().method() === "POST" && response.url().endsWith("/v1/auth/email/verification"));
    await signUp(page, "m@example.com");
    await expect(page).toHaveURL(/verify-email/);
    expect((await verification).ok()).toBe(true);
    await shot(page, "m-verify");
    expect(await hasHScroll(page), "verify-email").toBe(false);
    await verifyEmail(page, "m@example.com");
    await expect(page.getByRole("heading", { name: /^Welcome/ })).toBeVisible();
    await shot(page, "m-dashboard");
    expect(await hasHScroll(page), "dashboard").toBe(false);
    await shot(page, "m-new-session-chooser");
    expect(await hasHScroll(page), "new session chooser").toBe(false);
    await openUpload(page);
    await expect(page.getByRole("heading", { name: "New session", exact: true })).toBeVisible();
    await shot(page, "m-new-session");
    expect(await hasHScroll(page), "new session").toBe(false);
    const sid = await uploadSession(page, {
      // The fixture STT ends at 4:06.
      codedSpan: { start: "00:00", end: "04:06", body: { start_ms: 0, end_ms: 246_000 } },
    });
    await expect(page.getByRole("button", { name: "This is the clinician" }).first()).toBeVisible({ timeout: 30_000 });
    await shot(page, "m-session-speakers");
    expect(await hasHScroll(page), "session/speaker gate").toBe(false);
    await confirmSpeaker(page);
    // The real local Engine can complete between frames. Coding copy is covered by
    // SessionPage's run-sub-label test and the visual processing browser proof.
    await expectReport(page, sid);
    await expect(page.getByText("0:00 to 4:06", { exact: true })).toBeVisible();
    await expectReportTableLayout(page, true);
    await expect(page.getByRole("heading", { name: "At a glance" })).toBeVisible();
    await expect(page.getByText(/Difference|Where Onolys disagrees/)).toHaveCount(0);
    await expect(page.getByRole("columnheader", { name: "You", exact: true })).toHaveCount(0);
    await shot(page, "m-report");
    expect(await hasHScroll(page), "report").toBe(false);
    await accountMenu(page, "Settings");
    await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
    await expect(page.getByRole("region", { name: "Usage" })).toBeVisible();
    await expect(page.getByRole("region", { name: "Account", exact: true })).toBeVisible();
    await shot(page, "m-settings");
    expect(await hasHScroll(page), "settings").toBe(false);
    const scenarios = page.waitForResponse((response) => response.url().endsWith("/v1/scenarios") && response.request().method() === "GET");
    await spa(page, "/interviews/new");
    expect((await scenarios).ok()).toBe(true);
    await expect(page.getByRole("combobox", { name: "Voice" })).toBeVisible();
    await expect(page.getByRole("button", { name: /Start interview/i })).toBeEnabled();
    await shot(page, "m-interview-new");
    expect(await hasHScroll(page), "interview new").toBe(false);
  });

  test("254-char email on verify page does not scroll sideways on a phone", async ({ page }) => {
    await signUp(page, `${"a".repeat(240)}@example.com`);
    await expect(page).toHaveURL(/verify-email/);
    expect(await hasHScroll(page)).toBe(false);
  });
});
