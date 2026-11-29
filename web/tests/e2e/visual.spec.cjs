// Visual + a11y evidence: light/dark screenshots (no pixel diff) and an axe gate
// (color-contrast + critical violations) per screen in both schemes. Runs in the `csp` project (stack build, loopback CSP).
const { test, expect } = require("@playwright/test");
const { FIX, signUp, spa, openUpload, accountMenu } = require("./helpers.cjs");
const { signUpVerified: verified } = require("./helpers.cjs");
const fs = require("fs");
const path = require("path");
const { watchCsp, axeGate: analyzeAxe } = require("./csp-helpers.cjs");

/**
 * Screens whose axe gate is temporarily waived in a scheme.
 * Key `<screen>@<scheme>` -> reason. Anything not listed here must be axe-clean. Empty = fully gated.
 */
const TODO = {};

// App readiness is semantic: Firestore keeps its real listener connection open.
const wait = (page) => expect(page.locator("main")).toBeVisible();

async function axeGate(page) {
  const violations = await analyzeAxe(page);
  await test.info().attach("axe-color-contrast-and-critical", {
    body: JSON.stringify({ url: page.url(), violations }, null, 2), contentType: "application/json",
  });
  return violations;
}

// Keep every shot with this test's native Playwright artifacts, including parallel runs.
async function shotTo(page, name, csp) {
  const target = test.info().outputPath("shots", `${name}.png`);
  fs.mkdirSync(path.dirname(target), { recursive: true });
  const shoot = () => page.screenshot({ path: target, fullPage: true });
  await (csp ? csp.ignoreStyleInjectionDuring(shoot) : shoot());
  await test.info().attach(name, { path: target, contentType: "image/png" });
}

/** Hold only the real signed local-blob PUT; release sends the original bytes to the API. */
async function holdUpload(page) {
  let release;
  let observed;
  const held = new Promise((resolve) => { observed = resolve; });
  const released = new Promise((resolve) => { release = resolve; });
  await page.route((url) => url.origin === "http://127.0.0.1:8000" && url.pathname.startsWith("/v1/_fake_blob/"), async (route) => {
    if (route.request().method() !== "PUT") return route.continue();
    expect(new URL(route.request().url()).searchParams.has("sig")).toBe(true);
    observed();
    await released;
    await route.continue();
  });
  return {
    held,
    async release() {
      const completed = page.waitForResponse((response) =>
        response.request().method() === "PUT" &&
        new URL(response.url()).origin === "http://127.0.0.1:8000" &&
        new URL(response.url()).pathname.startsWith("/v1/_fake_blob/"));
      release();
      expect((await completed).ok(), "Original signed PUT reaches the real local blob handler").toBe(true);
    },
  };
}

/** Upload the fixture through the real API and land on its session page. */
async function startSession(page, email, title) {
  await verified(page, email);
  await openUpload(page);
  if (title) await page.getByLabel(/title/i).fill(title);
  await page.getByLabel("Change goal").fill("Walk more");
  await page.locator("input[type=file]").setInputFiles(FIX("ten-min.mp3"));
  await page.getByRole("button", { name: "Start", exact: true }).click();
  await expect(page).toHaveURL(/\/sessions\/(?!new$)[^/]+$/);
}
const gate = (page) => expect(page.getByRole("button", { name: "This is the clinician" }).first()).toBeVisible({ timeout: 45_000 });

const SIGNED_OUT = {
  login: (p) => p.goto("/login"),
  signup: (p) => p.goto("/signup"),
  "forgot-password": (p) => p.goto("/forgot-password"),
  "auth-action": async (p) => {
    await p.goto("/auth/action?mode=resetPassword&oobCode=x");
    await expect(p.getByRole("heading", { name: "Reset link expired", exact: true })).toBeVisible();
  },
  sample: (p) => p.goto("/sample"),
  privacy: (p) => p.goto("/privacy"),
  terms: (p) => p.goto("/terms"),
  "not-found": (p) => p.goto("/nope"),
  "sample-transcript-dialog": async (p) => {
    await p.goto("/sample");
    await p.getByRole("button", { name: "Open coded transcript" }).click();
    await expect(p.getByRole("dialog", { name: "Coded transcript" })).toBeVisible();
  },
};

const SIGNED_IN = {
  verify: async (p) => {
    await signUp(p, "v@example.com");
    await expect(p.getByRole("button", { name: "I've verified" })).toBeVisible();
  },
  chooser: async (p) => { await verified(p, "a@example.com"); },
  "sessions-list": async (p) => {
    await verified(p, "b@example.com");
    await spa(p, "/sessions");
    await expect(p.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(p.getByRole("link", { name: "Start a new session", exact: true })).toBeVisible();
  },
  "sessions-list-populated": async (p) => {
    await verified(p, "h@example.com");
    for (const goal of ["One", "Two"]) {
      await openUpload(p);
      await p.getByLabel("Change goal").fill(goal);
      await p.locator("input[type=file]").setInputFiles(FIX("ten-min.mp3"));
      await p.getByRole("button", { name: "Start", exact: true }).click();
      await expect(p).toHaveURL(/\/sessions\/(?!new$)[^/]+$/);
    }
    await spa(p, "/sessions");
    await expect(p.getByRole("list").getByRole("listitem").first()).toBeVisible();
    await expect(p.locator("[data-slot=badge][data-tone]").first()).toBeVisible();
  },
  upload: async (p) => { await verified(p, "c@example.com"); await openUpload(p); await expect(p.getByLabel("Change goal")).toBeVisible(); },
  "interview-new": async (p) => { await verified(p, "d@example.com"); await p.getByRole("link", { name: /Start AI Interview/ }).click(); await expect(p).toHaveURL(/interviews\/new/); await expect(p.getByRole("combobox", { name: "Voice" })).toBeVisible(); },
  session: async (p) => {
    await verified(p, "e@example.com");
    await openUpload(p);
    await p.getByLabel("Change goal").fill("Walk more");
    await p.locator("input[type=file]").setInputFiles(FIX("ten-min.mp3"));
    await p.getByRole("button", { name: "Start", exact: true }).click();
    await expect(p).toHaveURL(/\/sessions\/(?!new$)[^/]+$/);
    await expect(p.getByRole("list", { name: "Progress" })).toBeVisible();
    await expect(p.getByRole("button", { name: "Delete session" })).toHaveCount(0);
  },
  "session-speaker-gate": async (p) => { await startSession(p, "i@example.com"); await gate(p); },
  "session-failed": async (p) => {
    await startSession(p, "j@example.com", "[fail:no_speech]"); // Combined local pipeline fails with the real user-file error.
    await expect(p.getByRole("alert").first()).toBeVisible({ timeout: 45_000 });
  },
  report: async (p) => {
    await startSession(p, "k@example.com");
    await gate(p);
    await p.getByRole("button", { name: "This is the clinician" }).first().click();
    await expect(p).toHaveURL(/\/sessions\/[^/]+\/reports\/1$/, { timeout: 60_000 });
    await expect(p.getByRole("heading", { name: "At a glance" })).toBeVisible();
  },
  "session-delete-dialog": async (p) => {
    await SIGNED_IN.report(p);
    await p.getByRole("button", { name: "Delete session" }).click();
    await expect(p.getByRole("alertdialog")).toBeVisible();
  },
  settings: async (p) => { await verified(p, "f@example.com"); await accountMenu(p, "Settings"); await expect(p.getByRole("heading", { name: "Settings" })).toBeVisible(); },
  "account-menu-open": async (p) => { await verified(p, "g@example.com"); await p.getByRole("button", { name: "Account menu" }).click(); await expect(p.getByRole("menuitem", { name: "Settings" })).toBeVisible(); },
};

const SCREENS = { ...SIGNED_OUT, ...SIGNED_IN };

for (const scheme of ["light", "dark"]) {
  test.describe(`${scheme} scheme`, () => {
    test.use({ colorScheme: scheme });
    for (const [name, go] of Object.entries(SCREENS)) {
      test(`${name}: screenshot + axe`, async ({ page }) => {
        const csp = await watchCsp(page);
        await go(page);
        await wait(page);
        expect(await page.evaluate(() => matchMedia("(prefers-color-scheme: dark)").matches)).toBe(scheme === "dark");
        await shotTo(page, `${scheme}-${name}`, csp);
        const todo = TODO[`${name}@${scheme}`];
        const bad = await axeGate(page);
        if (todo) {
          test.info().annotations.push({ type: "axe-waived", description: `${todo}: ${bad.length} violation(s)` });
        } else {
          expect(bad, `axe ${scheme} ${name}`).toEqual([]);
        }
        expect(await csp.all()).toEqual([]);
      });
    }

    // Real upload, transcription and speaker-choice phases, including all progress controls.
    test("processing screen: upload, background, waiting phases", async ({ page }) => {
      const csp = await watchCsp(page);
      const upload = await holdUpload(page);
      await verified(page, `p-${scheme}@example.com`);
      await openUpload(page);
      await page.getByLabel("Change goal").fill("Walk more");
      await page.locator("input[type=file]").setInputFiles(FIX("ten-min.mp3"));
      await page.getByRole("button", { name: "Start", exact: true }).click();
      await expect(page).toHaveURL(/\/sessions\/(?!new$)[^/]+$/);

      const phase = async (name, hint) => {
        await expect(page.locator("[data-slot=hint]")).toHaveText(hint, { timeout: 45_000 });
        const current = page.locator("li[data-status=current]");
        await expect(current.getByText("In progress")).toBeVisible();
        await expect(current.locator("[data-slot=spinner]").first()).toBeVisible();
        await expect(page.getByRole("progressbar", { name: "Overall progress" })).toBeVisible();
        await expect(page.getByText(/^\d+%$/)).toBeVisible();
        await expect(page.getByText(/^Elapsed /)).toBeVisible();
        await wait(page);
        await shotTo(page, `${scheme}-processing-${name}`, csp);
        const bad = await axeGate(page);
        expect(bad, `axe ${scheme} processing ${name}`).toEqual([]);
      };

      await upload.held;
      await phase("upload", "Keep this tab open until upload finishes");
      await upload.release();
      await expect(page.getByRole("status")).toContainText("Transcribing the recording.");
      await phase("background", "You can close this tab — we'll keep working");
      await gate(page);
      await phase("waiting", "We'll wait here for your choice");
      expect(await csp.all()).toEqual([]);
    });

    test("processing screen: reduced motion shows no spinner animation", async ({ page }) => {
      const csp = await watchCsp(page);
      await page.emulateMedia({ reducedMotion: "reduce" });
      const upload = await holdUpload(page);
      await startSession(page, `rm-${scheme}@example.com`);
      await upload.held;
      const spinner = page.locator("li[data-status=current] [data-slot=spinner]").first();
      await expect(spinner).toBeVisible({ timeout: 45_000 });
      const anim = () => spinner.evaluate((el) => (el.isConnected ? getComputedStyle(el).animationName : "detached"));
      await expect.poll(anim).toBe("none");
      // control: with motion allowed the same spinner animates
      await page.emulateMedia({ reducedMotion: "no-preference" });
      await expect.poll(anim).toBe("spin");
      await upload.release();
      expect(await csp.all()).toEqual([]);
    });

    test("mobile 390px: shell + chooser + sample", async ({ browser }) => {
      const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, colorScheme: scheme, baseURL: test.info().project.use.baseURL });
      const page = await ctx.newPage();
      const csp = await watchCsp(page);
      for (const r of ["/login", "/sample"]) {
        await page.goto(r);
        await wait(page);
        await shotTo(page, `${scheme}-mobile-${r.replace(/\W/g, "_")}`, csp);
        expect(await page.evaluate(() => matchMedia("(prefers-color-scheme: dark)").matches)).toBe(scheme === "dark");
        const bad = await axeGate(page);
        if (!TODO[`mobile${r}@${scheme}`]) expect(bad, `axe ${scheme} mobile ${r}`).toEqual([]);
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
      }
      // Sample coded-transcript dialog at phone width (full-screen dialog).
      await page.getByRole("button", { name: "Open coded transcript" }).click();
      await expect(page.getByRole("dialog", { name: "Coded transcript" })).toBeVisible();
      await shotTo(page, `${scheme}-mobile-sample-transcript-dialog`, csp);
      const dlgBad = await axeGate(page);
      expect(dlgBad, `axe ${scheme} mobile transcript dialog`).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
      await page.keyboard.press("Escape");
      await expect(page.getByRole("dialog", { name: "Coded transcript" })).toHaveCount(0);
      await expect(page.getByRole("button", { name: "Open coded transcript" })).toBeFocused();
      expect(await csp.all()).toEqual([]);
      await ctx.close();
    });
  });
}
