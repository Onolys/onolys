const { expect } = require("@playwright/test");
const { signUp, emailFor } = require("./helpers.cjs");

const AUTH_EMULATOR = "http://127.0.0.1:9099";
const PROJECT = "demo-onolys";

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

/** Every test creates its own account in the UI; no preverified users or fake tokens. */
async function signUpVerified(page, email = "stack@example.com") {
  const verification = page.waitForResponse((response) =>
    response.request().method() === "POST" && response.url().endsWith("/v1/auth/email/verification"));
  await signUp(page, email);
  await expect(page).toHaveURL(/\/verify-email/);
  expect((await verification).ok()).toBe(true);
  await verifyEmail(page, email);
  await expect(page.getByRole("heading", { name: /^Welcome/ })).toBeVisible();
}

module.exports = { signUpVerified, verifyEmail };

const { FIX, openUpload } = require("./helpers.cjs");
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

async function uploadSession(page, { title = "Visit 3", rating = false, dbl = false } = {}) {
  await openUpload(page);
  await page.getByLabel(/Title/i).fill(title);
  if (!rating) await page.getByLabel("Change goal", { exact: true }).fill("Walk more in the evenings");
  await page.locator("input[type=file]").setInputFiles(FIX("ten-min.mp3"));
  const start = page.getByRole("button", { name: "Start", exact: true });
  await expect(start).toBeEnabled();
  if (dbl) await start.dblclick();
  else await start.click();
  await expect(page).toHaveURL(/\/sessions\/(?!new$)[^/]+$/);
  return new URL(page.url()).pathname.split("/")[2];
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

module.exports = { ...module.exports, observeApi, api, uploadSession, confirmSpeaker, expectReport, firestore };
