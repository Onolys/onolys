const path = require("path");
const fs = require("fs");
const { expect } = require("@playwright/test");

const SHOTS = path.join(__dirname, "test-results", "shots"); // gitignored; only written with E2E_SHOTS=1
const FIX = (f) => path.join(__dirname, "fixtures", f);
const PW = "password1";

async function shot(page, name) {
  if (process.env.E2E_SHOTS !== "1") return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `spec-${name}.png`) });
}

/** Collect console errors, page errors, failed requests and 4xx/5xx responses (noise filtered). */
function collect(page) {
  const out = { console: [], pageerrors: [], failed: [], http: [], requests: [] };
  page.on("console", (m) => {
    if (m.type() === "error") out.console.push(m.text().slice(0, 300));
  });
  page.on("pageerror", (e) => out.pageerrors.push(String(e).slice(0, 300)));
  page.on("requestfailed", (r) => {
    if (/^blob:|ERR_ABORTED/.test(r.url() + (r.failure()?.errorText || ""))) return; // media probe / vite aborts
    out.failed.push(`${r.method()} ${r.url().slice(0, 150)}`);
  });
  page.on("response", (r) => {
    if (r.status() >= 400) out.http.push(`${r.status()} ${r.request().method()} ${r.url().slice(0, 150)}`);
  });
  page.on("request", (r) => out.requests.push(`${r.method()} ${r.url()}`));
  return out;
}

// Every spec signs up a fresh user against the local Firebase Auth emulator.
const AUTH_EMULATOR = "http://127.0.0.1:9099";
const PROJECT = "demo-onolys";
const emails = new WeakMap();
/** The unique address this page signs up with for the readable address `email` (`a@x.com` -> `a-k3j9x2@x.com`). */
function emailFor(page, email) {
  const known = emails.get(page) ?? new Map();
  emails.set(page, known);
  if (!known.has(email)) {
    const [local, domain] = email.split("@");
    const tag = Math.random().toString(36).slice(2, 8);
    known.set(email, local.length + tag.length + domain.length + 2 > 254 ? email : `${local}-${tag}@${domain}`);
  }
  return known.get(email);
}
/** Read this account's real action code, then complete verification through the app. */
async function verifyEmail(page, email, { actionPage = page, continueToApp = true } = {}) {
  let action;
  // Official emulator endpoint: https://firebase.google.com/docs/reference/rest/auth#retrieve_out-of-band_authentication_codes
  await expect.poll(async () => {
    const response = await page.request.get(`${AUTH_EMULATOR}/emulator/v1/projects/${PROJECT}/oobCodes`);
    expect(response.ok()).toBe(true);
    const { oobCodes = [] } = await response.json();
    action = oobCodes.findLast((code) => code.requestType === "VERIFY_EMAIL" && code.email === emailFor(page, email));
    return Boolean(action?.oobCode);
  }, { message: "The real API issues a verification action for the new account" }).toBe(true);

  const params = new URLSearchParams({ mode: "verifyEmail", oobCode: action.oobCode });
  await actionPage.goto(`/auth/action?${params}`);
  await actionPage.getByRole("button", { name: "Verify my email", exact: true }).click();
  await expect(actionPage.getByRole("heading", { name: "Email verified", exact: true })).toBeVisible();
  if (continueToApp) await actionPage.getByRole("button", { name: "Continue", exact: true }).click();
}

/** Presses "I've verified" if the verify page is still showing it (it may already have noticed the verification and moved on). */
const confirmVerified = (page) => page.getByRole("button", { name: "I've verified" }).click({ timeout: 3_000 }).catch(() => {});

const field = (page, label) => page.getByLabel(label, { exact: true });
async function signUp(page, email, pw = PW) {
  await page.goto("/signup");
  await field(page, "Email").fill(emailFor(page, email));
  await field(page, "Password").fill(pw);
  await field(page, "Confirm password").fill(pw);
  await page.getByRole("button", { name: "Create account" }).click();
}
async function signUpVerified(page, email = "stack@example.com") {
  const verification = page.waitForResponse((response) =>
    response.request().method() === "POST" && response.url().endsWith("/v1/auth/email/verification"));
  await signUp(page, email);
  await expect(page).toHaveURL(/\/verify-email/);
  expect((await verification).ok()).toBe(true);
  await verifyEmail(page, email);
  await expect(page.getByRole("heading", { name: /^Welcome/ })).toBeVisible();
}

/** In-app navigation without reloading the current document. */
async function spa(page, url) {
  await page.evaluate((u) => {
    history.pushState({}, "", u);
    dispatchEvent(new PopStateEvent("popstate"));
  }, url);
}
/** Open the avatar account menu and choose an item (Settings link / Sign out button). */
async function accountMenu(page, item) {
  await page.getByRole("button", { name: "Account menu" }).click();
  await page.getByRole("menuitem", { name: item, exact: true }).click();
  await expect(page.getByRole("menu")).toHaveCount(0); // Radix exit animation: reopening the trigger mid-close re-dismisses it
}
async function signOutViaSettings(page) {
  await accountMenu(page, "Settings");
  await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Settings" })).toBeFocused(); // menu close must not steal page-change focus
  await accountMenu(page, "Sign out");
}
/** From the New Session chooser (nav "New Session"), open the upload page via the "Code a recording" card. */
async function openUpload(page) {
  await page.locator("header nav a", { hasText: "New Session" }).click();
  await page.getByRole("main").getByRole("link", { name: "New session", exact: true }).click();
}
const navLinks = (page) => page.locator("header nav a").allTextContents();
const hasHScroll = (page) => page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
const path_ = (page) => { const u = new URL(page.url()); return u.pathname + u.search; };

const API = "http://127.0.0.1:8000/v1";
const FIRESTORE = `http://127.0.0.1:8080/v1/projects/${PROJECT}/databases/(default)/documents`;
const credentials = new WeakMap();

/** Observe the browser's real Firebase credential without logging or persisting it. */
function observeApi(page) {
  page.on("request", (request) => {
    if (request.url().startsWith(`${API}/`)) {
      const authorization = request.headers().authorization;
      if (authorization) credentials.set(page, authorization);
    }
  });
}

async function api(page, path, { method = "GET", data } = {}) {
  const authorization = credentials.get(page);
  expect(Boolean(authorization), "A real authenticated UI request has supplied the credential").toBe(true);
  return page.request.fetch(`${API}${path}`, { method, data, headers: { authorization } });
}

async function requireOkResponse(response, route) {
  if (response.ok()) return;
  const body = await response.text();
  throw new Error(`${route} returned ${response.status()}: ${body.slice(0, 300)}`);
}

async function uploadSession(page, { title = "Visit 3", dbl = false, codedSpan } = {}) {
  await openUpload(page);
  await page.getByLabel(/Title/i).fill(title);
  await page.getByLabel("Change goal", { exact: true }).fill("Walk more in the evenings");
  await page.locator("input[type=file]").setInputFiles(FIX("ten-min.mp3"));
  if (codedSpan) {
    const spanStart = page.getByLabel("Span start (mm:ss)");
    const spanEnd = page.getByLabel("Span end (mm:ss)");
    await expect(spanStart).toHaveAttribute("inputmode", "text");
    await expect(spanEnd).toHaveAttribute("inputmode", "text");
    await spanStart.fill(codedSpan.start);
    await spanEnd.fill(codedSpan.start);
    await expect(page.getByRole("alert")).toHaveText("The end must be after the start.");
    await expect(page.getByRole("button", { name: "Start", exact: true })).toBeDisabled();
    await spanEnd.fill(codedSpan.end);
  }
  const start = page.getByRole("button", { name: "Start", exact: true });
  await expect(start).toBeEnabled();
  // Register both waits before clicking. Check each response as it arrives so a failed create is
  // reported immediately even when no audio request follows.
  const created = page.waitForResponse((r) => r.request().method() === "POST" && r.url() === `${API}/sessions`, { timeout: 30_000 })
    .then(async (response) => {
      await requireOkResponse(response, "POST /v1/sessions");
      if (codedSpan) expect(response.request().postDataJSON().coded_span).toEqual(codedSpan.body);
    });
  const audio = page.waitForResponse((r) => r.request().method() === "POST" && /\/v1\/sessions\/[^/]+\/audio$/.test(r.url()), { timeout: 30_000 })
    .then((response) => requireOkResponse(response, "POST /v1/sessions/{id}/audio"));
  await Promise.all([created, audio, dbl ? start.dblclick() : start.click()]);
  await expect(page).toHaveURL(/\/sessions\/(?!new$)[^/]+$/, { timeout: 30_000 });
  return new URL(page.url()).pathname.split("/")[2];
}

async function expectReportTableLayout(page, stacked) {
  for (const name of ["Summary scores", "Behaviour counts"]) {
    const table = page.getByRole("table", { name });
    await expect(table).toHaveCSS("display", stacked ? "block" : "table");
    const label = table.locator(".ui-table-cell-label").first();
    if (stacked) await expect(label).toBeVisible();
    else await expect(label).toBeHidden();
    expect(await table.evaluate((element) => element.scrollWidth <= element.clientWidth + 1), name).toBe(true);
  }
}

async function confirmSpeaker(page) {
  await page.getByRole("button", { name: "This is the clinician" }).first().click({ timeout: 30_000 });
  await expect(page.getByRole("list", { name: "Speakers" })).toHaveCount(0);
}

async function expectReport(page, sid) {
  await expect(page).toHaveURL(new RegExp(`/sessions/${sid}/reports/1$`), { timeout: 60_000 });
  await expect(page.getByRole("heading", { level: 1, name: "Report", exact: true })).toBeVisible();
  await expect(page.getByRole("region", { name: "At a glance" })).toContainText("Cultivating Change Talk");
  await expect(page.getByRole("button", { name: /run again|edit my rating|submit rating|no rating/i })).toHaveCount(0);
  await expect(page.getByRole("combobox", { name: "Version" })).toHaveCount(0);
}

/** Vendor REST access is limited to the local emulator and this test's observed document. */
async function firestore(page, path, fields) {
  const response = await page.request.fetch(`${FIRESTORE}/${path}${fields ? `?${new URLSearchParams(Object.keys(fields).map((key) => ["updateMask.fieldPaths", key]))}` : ""}`, {
    method: fields ? "PATCH" : "GET",
    headers: { authorization: "Bearer owner" },
    ...(fields ? { data: { fields } } : {}),
  });
  expect(response.ok()).toBe(true);
  return response.json();
}

module.exports = { SHOTS, FIX, PW, shot, collect, field, emailFor, verifyEmail, confirmVerified, signUp, signUpVerified, spa, openUpload, accountMenu, signOutViaSettings, navLinks, hasHScroll, path_, observeApi, api, uploadSession, expectReportTableLayout, confirmSpeaker, expectReport, firestore };
