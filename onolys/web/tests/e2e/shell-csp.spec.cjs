// Built stack app under CSP: browser violations and an intentional enforcement control.
const { test, expect, devices } = require("@playwright/test");
const { spa, accountMenu } = require("./helpers.cjs");
const { signUpVerified, observeApi, uploadSession, confirmSpeaker, expectReport } = require("./helpers.cjs");
const { shotTo, watchCsp } = require("./csp-helpers.cjs");

// eslint-disable-next-line @typescript-eslint/no-unused-vars
const { defaultBrowserType, ...iphone } = devices["iPhone 13"];

test.describe("CSP smoke: zero violations under the stack CSP", () => {
  test("the preview enforces CSP and the listener catches a violation @smoke", async ({ page }) => {
    const csp = await watchCsp(page);
    await page.goto("/login");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    expect(await csp.all()).toEqual([]);
    // A deliberate inline style must trip the listener to prove browser enforcement.
    await page.evaluate(() => {
      const s = document.createElement("style");
      s.textContent = "body{outline:1px solid red}";
      document.head.appendChild(s);
      document.body.setAttribute("style", "color:red");
    });
    await expect.poll(async () => (await csp.all()).length).toBeGreaterThan(0);
    expect((await csp.all()).join("\n")).toMatch(/style-src/);
  });

  test("signed-out shell, focus rings, 404, privacy @smoke", async ({ page }) => {
    const csp = await watchCsp(page);
    await page.goto("/login");
    for (let i = 0; i < 6; i++) await page.keyboard.press("Tab"); // focus rings on links/inputs/buttons
    expect(await csp.all()).toEqual([]);
    await page.goto("/privacy");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    expect(await csp.all()).toEqual([]);
    await page.goto("/nope");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    expect(await csp.all()).toEqual([]);
  });

  test("account menu, current settings, native select, session DeleteDialog", async ({ page }) => {
    const csp = await watchCsp(page);
    observeApi(page);
    await signUpVerified(page, "csp@example.com");
    expect(await csp.all()).toEqual([]);

    await page.getByRole("button", { name: "Account menu" }).click();
    await expect(page.getByRole("menuitem", { name: "Settings" })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("menu")).toHaveCount(0); // let the exit animation finish before reopening
    await expect(page.getByRole("button", { name: "Account menu" })).toBeFocused(); // Escape returns focus
    await accountMenu(page, "Settings");
    await expect(page.getByRole("region", { name: "Usage" })).toBeVisible();
    await expect(page.getByRole("region", { name: "Account", exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: /Create API key|Regenerate|Sign out/ })).toHaveCount(0);

    await spa(page, "/sessions/new"); // native <select>: choose / change
    const lang = page.getByRole("combobox").first();
    await expect(lang).toBeVisible();
    const options = await lang.locator("option").evaluateAll((o) => o.map((x) => x.value));
    expect(options.length).toBeGreaterThan(1);
    await lang.selectOption(options[1]);
    await lang.selectOption(options[0]);
    expect(await csp.all()).toEqual([]);

    const scenarios = page.waitForResponse((response) => response.url().endsWith("/v1/scenarios") && response.request().method() === "GET");
    await spa(page, "/interviews/new"); // native voice picker: choose / change
    expect((await scenarios).ok()).toBe(true);
    const voice = page.getByRole("combobox", { name: "Voice" });
    await expect(voice).toBeVisible();
    const voices = await voice.locator("option").evaluateAll((o) => o.map((x) => x.value));
    expect(voices.length).toBeGreaterThan(1);
    await voice.selectOption(voices[1]);
    await voice.selectOption(voices[0]);
    expect(await csp.all()).toEqual([]);

    await spa(page, "/new");
    const sid = await uploadSession(page);
    await expect(page.getByRole("button", { name: "This is the clinician" }).first()).toBeVisible({ timeout: 30_000 });
    await expect(page.getByRole("button", { name: "Delete session" })).toHaveCount(0);
    await confirmSpeaker(page);
    await expectReport(page, sid);
    await page.getByRole("button", { name: "Delete session" }).click();
    await expect(page.getByRole("alertdialog")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("button", { name: "Delete session" })).toBeFocused();
    expect(await csp.all()).toEqual([]);
  });

  test("coded-transcript dialog at mobile viewport: open, pointed scroll/highlight, focus return @smoke", async ({ browser, baseURL }) => {
    const ctx = await browser.newContext({ ...iphone, isMobile: process.env.E2E_BROWSER !== "firefox", deviceScaleFactor: 1, baseURL });
    // Firebase's mobile Auth startup must stay offline in the emulator stack.
    const googleRequests = [];
    await ctx.route("https://apis.google.com/**", (route) => {
      googleRequests.push(route.request().url());
      return route.abort();
    });
    const page = await ctx.newPage();
    const csp = await watchCsp(page);
    await page.goto("/sample");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.getByRole("banner").getByRole("link", { name: "Log in", exact: true })).toBeVisible();
    expect(googleRequests).toEqual([]);
    const opener = page.getByRole("button", { name: "Open coded transcript" });
    await opener.click();
    const dlg = page.getByRole("dialog", { name: "Coded transcript" });
    await expect(dlg).toBeVisible();
    await dlg.getByRole("button", { name: "Close" }).click();
    await expect(dlg).toHaveCount(0);
    await expect(opener).toBeFocused();
    // pointed utterance: opens at that row, highlights it
    const link = page.getByRole("link", { name: /^Open utterance \d+$/ }).first();
    await link.scrollIntoViewIfNeeded();
    await link.click();
    await expect(dlg.locator(".hl")).toHaveCount(1);
    await shotTo(page, "mobile-coded-transcript", csp, { fullPage: false });
    await page.keyboard.press("Escape");
    await expect(dlg).toHaveCount(0);
    await expect(link).toBeFocused();
    expect(await csp.all()).toEqual([]);
    await ctx.close();
  });
});
