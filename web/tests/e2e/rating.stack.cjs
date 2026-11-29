const { test, expect } = require("@playwright/test");
const { signUpVerified, verifyEmail, observeApi, api, uploadSession, confirmSpeaker, expectReport, firestore } = require("./stack-helpers.cjs");
const { signUp } = require("./helpers.cjs");
const { retryFailedRun } = require("./session-fixtures.cjs");

test.beforeEach(({ page }) => observeApi(page));

async function submitRating(page, { noRating = false, score } = {}) {
  await page.getByLabel("Change goal", { exact: true }).fill("Walk more in the evenings");
  if (score) await page.getByLabel("Cultivating Change Talk score", { exact: true }).selectOption(score);
  await page.getByRole("button", { name: noRating ? /No rating/ : "Submit rating", exact: !noRating }).click();
  const sid = new URL(page.url()).pathname.split("/")[2];
  await expect.poll(async () => Boolean((await (await api(page, `/sessions/${sid}/rating`)).json()).final?.rating_id)).toBe(true);
}

async function oneRun(page, sid) {
  const runs = (await (await api(page, `/sessions/${sid}/runs`)).json()).items;
  expect(runs).toHaveLength(1);
  return runs[0];
}

test("rating journey: real signup verification, final rating, one immutable report and no version picker", async ({ page }) => {
  const email = "journey-rating@example.com";
  let verificationRequests = 0;
  page.on("request", (r) => { if (r.url().endsWith("/v1/auth/email/verification") && r.method() === "POST") verificationRequests++; });
  await signUp(page, email);
  await expect(page).toHaveURL(/\/verify-email/);
  await expect(page.getByText(/spam/i)).toBeVisible();
  await page.getByRole("button", { name: "I've verified", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("haven't seen your verification");
  expect(verificationRequests).toBe(1);
  await verifyEmail(page, email);
  await expect(page.getByRole("heading", { name: /^Welcome/ })).toBeVisible();
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Sessions", exact: true }).click();
  await expect(page.getByRole("link", { name: "Start a new session", exact: true })).toBeVisible();
  const sid = await uploadSession(page, { rating: true });
  await submitRating(page, { score: "3" });
  const before = await (await api(page, `/sessions/${sid}`)).json();
  expect(before.flags.rating_submitted).toBe(true);
  expect((await (await api(page, `/sessions/${sid}/runs`)).json()).items).toHaveLength(0);
  await confirmSpeaker(page);
  await expectReport(page, sid);
  await expect(page.getByRole("region", { name: "Feedback: ideas to try", exact: true })).toBeVisible();
  await expect(page.getByRole("region", { name: "Behaviour counts", exact: true })).toBeVisible();
  const run = await oneRun(page, sid);
  const final = await (await api(page, `/sessions/${sid}/rating`)).json();
  expect(final.final.no_rating).toBe(false);
  expect(run.rating_id).toBe(final.final.rating_id);
  const frozen = await api(page, `/sessions/${sid}/rating`, { method: "PUT", data: { final: true, no_rating: true, card: { change_goal: "Changed after final report" } } });
  expect(frozen.status()).toBe(409);
  expect((await frozen.json()).details[0].code).toBe("rating_final");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Sessions", exact: true }).click();
  await page.getByRole("link", { name: /Visit 3/ }).click();
  await expectReport(page, sid);
  expect(await oneRun(page, sid)).toEqual(run);
});

test("rating journey: No rating card yields a final Onolys-only report", async ({ page }) => {
  await signUpVerified(page, "journey-no-rating@example.com");
  const sid = await uploadSession(page, { rating: true });
  await confirmSpeaker(page);
  await submitRating(page, { noRating: true });
  await expectReport(page, sid);
  await expect(page.getByRole("region", { name: "At a glance" }).getByText(/differs/)).toHaveCount(0);
  await expect(page.getByRole("region", { name: "Where Onolys disagrees" })).toHaveCount(0);
  expect((await (await api(page, `/sessions/${sid}/rating`)).json()).final.no_rating).toBe(true);
  await oneRun(page, sid);
});

test("rating journey: system failure reference and real Retry reuse the final rating", async ({ page }) => {
  await signUpVerified(page, "journey-rating-retry@example.com");
  const sid = await uploadSession(page, { title: "Rating retry [fail:code]", rating: true });
  await confirmSpeaker(page);
  await submitRating(page, { score: "3" });
  await retryFailedRun(page, sid);
});

test("rating journey: real daily cap holds auto-start with reset time, then manual Start succeeds", async ({ page }) => {
  await signUpVerified(page, "journey-cap@example.com");
  const sid = await uploadSession(page, { title: "Cap held", rating: true });
  const session = await firestore(page, `sessions/${sid}`);
  const uid = session.fields.uid.stringValue;
  // Scope the quota override to this fresh user's pre-start fixture; the API decides the held state.
  const limits = (day) => ({ limits: { mapValue: { fields: { eval: { mapValue: { fields: { day: { integerValue: String(day) } } } } } } } });
  await firestore(page, `users/${uid}`, limits(0));
  await submitRating(page, { score: "3" });
  await confirmSpeaker(page);
  await expect(page.getByRole("status")).toContainText(/You've reached today's limit\. You can start the rating after .+\./);
  expect((await (await api(page, `/sessions/${sid}/runs`)).json()).items).toHaveLength(0);
  await firestore(page, `users/${uid}`, limits(20));
  await page.reload();
  const response = page.waitForResponse((r) => r.url().endsWith(`/sessions/${sid}/runs`) && r.request().method() === "POST");
  await page.getByRole("button", { name: "Start", exact: true }).click();
  expect((await response).status()).toBe(202);
  await expectReport(page, sid);
  await oneRun(page, sid);
});
