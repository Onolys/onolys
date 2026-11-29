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
