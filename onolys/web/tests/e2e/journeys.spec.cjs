const { test, expect } = require("@playwright/test");
const { signUpVerified, observeApi, api, uploadSession, confirmSpeaker, expectReport } = require("./helpers.cjs");
const { accountMenu } = require("./helpers.cjs");

test.beforeEach(({ page }) => observeApi(page));

test("default journey: signup, verify, goal and audio, clinician, one final report without comparison", async ({ page }) => {
  await signUpVerified(page, "journey-default@example.com");
  const sid = await uploadSession(page);
  await expect(page.getByRole("status")).toContainText("Transcribing the recording.", { timeout: 30000 });
  await expect(page.getByLabel("Cultivating Change Talk score")).toHaveCount(0);
  await expect(page.getByRole("button", { name: /submit rating|no rating/i })).toHaveCount(0);
  await confirmSpeaker(page);
  await expectReport(page, sid);
  const glance = page.getByRole("region", { name: "At a glance" });
  await expect(glance.getByText(/differs|Difference/)).toHaveCount(0);
  await expect(glance.getByRole("columnheader", { name: "You", exact: true })).toHaveCount(0);
  await expect(page.getByRole("region", { name: "Where Onolys disagrees" })).toHaveCount(0);
  const detail = await (await api(page, `/sessions/${sid}`)).json();
  expect(detail.flags.rating_submitted).toBe(true);
  expect((await (await api(page, `/sessions/${sid}/runs`)).json()).items).toHaveLength(1);
});

test("default journey: system failure is final, offers a new session and no Retry", async ({ page }) => {
  await signUpVerified(page, "journey-failure@example.com");
  const sid = await uploadSession(page, { title: "Failure fixture [fail:code]" });
  await confirmSpeaker(page);
  const card = page.getByRole("alert");
  await expect(card).toContainText(`Reference: ${sid}`, { timeout: 60_000 });
  await expect(card.getByRole("link", { name: "Start a new session", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: /^Retry/ })).toHaveCount(0);
  const runs = (await (await api(page, `/sessions/${sid}/runs`)).json()).items;
  expect(runs).toHaveLength(1);
  expect(runs[0].status).toBe("failed");
});

test("deletion journey: sessions to report to confirmed deletion persists after reload", async ({ page }) => {
  await signUpVerified(page, "journey-delete@example.com");
  const sid = await uploadSession(page, { title: "Doomed visit" });
  await confirmSpeaker(page);
  await expectReport(page, sid);
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Sessions", exact: true }).click();
  await page.getByRole("link", { name: /Doomed visit/ }).click();
  await expectReport(page, sid);
  await page.getByRole("button", { name: "Delete session", exact: true }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Delete permanently", exact: true }).click();
  await expect(page).toHaveURL(/\/sessions$/);
  await expect(page.getByText(/Onolys codes a recorded session/i)).toBeVisible();
  await page.reload();
  await expect(page.getByRole("link", { name: /Doomed visit/ })).toHaveCount(0);
  await expect.poll(async () => (await api(page, `/sessions/${sid}`)).status()).toBe(404);
});

test("settings journey: account usage without API tools and return to sessions", async ({ page }) => {
  await signUpVerified(page, "journey-settings@example.com");
  await accountMenu(page, "Settings");
  const main = page.getByRole("main");
  const usage = await (await api(page, "/usage")).json();
  expect(usage.eval.month.used).toBe(0);
  await expect(main.getByRole("region", { name: "Usage", exact: true })).toContainText(`${usage.eval.month.cap} of ${usage.eval.month.cap} left this month`);
  await expect(main.getByText(/account removal/i)).toBeVisible();
  await expect(main.getByRole("button", { name: /API key|Sign out/i })).toHaveCount(0);
  await expect(main.getByRole("link", { name: "API docs" })).toHaveCount(0);
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Sessions", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Sessions", exact: true })).toBeVisible();
});

test("sample journey: login footer opens report and transcript without API requests", async ({ page, context }) => {
  const requests = [];
  context.on("request", (request) => { if (request.url().startsWith("http://127.0.0.1:8000/v1/")) requests.push(request.url()); });
  await page.goto("/login");
  const sample = page.getByRole("contentinfo").getByRole("link", { name: "Sample report", exact: true });
  await expect(sample).toHaveAttribute("href", "/sample");
  await expect(sample).toHaveAttribute("target", "_blank");
  const popup = page.waitForEvent("popup");
  await sample.click();
  const report = await popup;
  await expect(report).toHaveURL(/\/sample$/);
  await expect(report.getByRole("heading", { level: 1, name: "Sample report", exact: true })).toBeVisible();
  await expect(report.getByRole("region", { name: "At a glance" })).toBeVisible();
  await report.getByRole("button", { name: "Open coded transcript", exact: true }).click();
  await expect(report.getByRole("dialog")).toBeVisible();
  await expect(report.getByRole("button", { name: /run again/i })).toHaveCount(0);
  expect(requests).toEqual([]);
});

test("user-file failure: real no-speech transcription stops with a final actionable error", async ({ page }) => {
  await signUpVerified(page, "journey-no-speech@example.com");
  const sid = await uploadSession(page, { title: "Silent visit [fail:no_speech]" });
  await expect(page.getByRole("alert")).toContainText(/speech/i, { timeout: 60_000 });
  const detail = await (await api(page, `/sessions/${sid}`)).json();
  expect(detail.status).toBe("failed");
  expect(detail.error.code).toBe("no_speech");
  expect(detail.error_kind).toBe("user_file");
  await expect(page.getByRole("button", { name: /^Retry/ })).toHaveCount(0);
  expect((await (await api(page, `/sessions/${sid}/runs`)).json()).items).toHaveLength(0);
});
