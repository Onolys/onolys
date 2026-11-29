const { expect } = require("@playwright/test");
const { api, firestore, expectReport } = require("./stack-helpers.cjs");

/** A genuine failed Engine run supplies every input; only its transient error visibility is seeded. */
async function retryFailedRun(page, sid) {
  await expect(page.getByRole("alert")).toContainText(`Reference: ${sid}`, { timeout: 60_000 });
  const prior = (await (await api(page, `/sessions/${sid}/runs`)).json()).items;
  expect(prior).toHaveLength(1);
  expect(prior[0].status).toBe("failed");
  const original = await firestore(page, `sessions/${sid}`);
  expect(original.fields.state.stringValue).toBe("failed");
  expect(original.fields.error.mapValue.fields.step.stringValue).toBe("run");
  const error = { mapValue: { fields: {
    code: { stringValue: "upstream_unavailable" }, step: { stringValue: "run" },
    kind: { stringValue: "transient" }, counted: { booleanValue: false },
  } } };
  // The existing marker causes permanent Engine failure. Restore only this test's title so the real retry can succeed.
  await firestore(page, `sessions/${sid}`, { title: { stringValue: "Recovered visit" }, error });
  await firestore(page, `sessions/${sid}/runs/${prior[0].run_id}`, { error: { stringValue: "upstream_unavailable" } });
  await firestore(page, `session_status/${sid}`, {
    error_code: { stringValue: "upstream_unavailable" }, error_kind: { stringValue: "transient" },
    retries_left: { integerValue: "3" }, counted: { booleanValue: false },
  });
  await page.reload();
  const card = page.getByRole("alert");
  await expect(card).toContainText(/service we depend on is busy/i);
  await expect(card).toContainText(`Reference: ${sid}`);
  const response = page.waitForResponse((r) => r.url().endsWith(`/sessions/${sid}/retry`) && r.request().method() === "POST");
  await card.getByRole("button", { name: "Retry", exact: true }).click({ timeout: 15_000 });
  expect((await response).status()).toBe(202);
  await expectReport(page, sid);
  await expect(page.getByRole("alert")).toHaveCount(0);
  const runs = (await (await api(page, `/sessions/${sid}/runs`)).json()).items;
  expect(runs).toHaveLength(2);
  expect(runs[1].run_id).not.toBe(runs[0].run_id);
  expect(runs[1].rating_id).toBe(runs[0].rating_id);
  expect(runs[1].n_runs).toBe(runs[0].n_runs);
  expect(runs[1].status).toBe("done");
}
module.exports = { retryFailedRun };
