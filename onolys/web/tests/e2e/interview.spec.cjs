const { test, expect } = require("@playwright/test");
const { accountMenu, api, observeApi, signUpVerified } = require("./helpers.cjs");
const { watchCsp } = require("./csp-helpers.cjs");

/** Supply only microphone input; the browser runs real worklets, recorder and network. */
async function installMicrophone(page) {
  await page.addInitScript(() => {
    if (!navigator.mediaDevices || !window.AudioContext) return;
    const contexts = [];
    navigator.mediaDevices.getUserMedia = async (constraints) => {
      if (!constraints?.audio || constraints.video) throw new DOMException("Audio only", "NotSupportedError");
      const context = new AudioContext();
      contexts.push(context);
      const oscillator = context.createOscillator();
      const gain = context.createGain();
      const destination = context.createMediaStreamDestination();
      oscillator.frequency.value = 220;
      gain.gain.value = 0.05;
      oscillator.connect(gain).connect(destination);
      oscillator.start();
      await context.resume();
      return destination.stream;
    };
    addEventListener("pagehide", () => contexts.forEach((context) => void context.close()));
  });
}

test("real voice relay authenticates, records and links a charged practice session @smoke", async ({ page }, testInfo) => {
  const csp = await watchCsp(page);
  observeApi(page);
  await installMicrophone(page);
  await page.goto("/");
  const supported = await page.evaluate(() => Boolean(
    navigator.mediaDevices && window.AudioContext && window.AudioWorkletNode && window.MediaRecorder,
  ));
  test.skip(!supported, "Browser lacks the Web Audio worklet or MediaRecorder needed by the interview engine");

  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  // Observe native WebSocket frames. The real server sends ready only after authenticating the upgrade.
  const relay = { connections: 0, sent: [], received: [], audioUp: 0, audioDown: 0, closed: false };
  page.on("websocket", (socket) => {
    if (!/^ws:\/\/127\.0\.0\.1:8000\/v1\/voice\//.test(socket.url())) return;
    relay.connections += 1;
    socket.on("framesent", ({ payload }) => {
      if (typeof payload !== "string") { relay.audioUp += payload.length; return; }
      const frame = JSON.parse(payload);
      relay.sent.push(frame.type);
    });
    socket.on("framereceived", ({ payload }) => {
      if (typeof payload !== "string") { relay.audioDown += payload.length; return; }
      const frame = JSON.parse(payload);
      relay.received.push(frame.type);
      if (frame.type === "ready") relay.ready = frame;
    });
    socket.on("close", () => { relay.closed = true; });
  });

  const initialUsage = page.waitForResponse((r) => r.url().endsWith("/v1/usage") && r.ok());
  await signUpVerified(page, "voice@example.com");
  const before = await (await initialUsage).json();
  await page.getByRole("link", { name: "Start AI Interview", exact: true }).click();
  expect(before.interview.month.used).toBe(0);
  await expect(page.getByRole("heading", { name: "AI interview", exact: true })).toBeVisible();
  const scenario = page.getByRole("radio").first();
  await scenario.check();
  const scenarioTitle = await scenario.locator("..").locator("strong").innerText();
  const voice = page.getByLabel("Voice", { exact: true });
  const selectedVoice = await voice.locator("option").last().getAttribute("value");
  await voice.selectOption(selectedVoice);
  await page.getByRole("button", { name: "Test microphone", exact: true }).click();
  await expect(page.getByRole("status")).toHaveText("Microphone works.");

  const creation = page.waitForResponse((r) => r.url().endsWith("/v1/interviews") && r.request().method() === "POST");
  await page.getByRole("button", { name: "Start interview", exact: true }).click();
  const createdResponse = await creation;
  expect(createdResponse.ok()).toBe(true);
  const interview = await createdResponse.json();
  expect(interview.state).toBe("created");
  expect(interview.voice_url).toBe(`ws://127.0.0.1:8000/v1/voice/${interview.interview_id}`);
  expect(interview.voice).toBe(selectedVoice);
  expect(interview.scenario.title).toBe(scenarioTitle);
  await expect(page.getByRole("heading", { name: interview.scenario.title, exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Start talking", exact: true }).click();
  await expect(page.getByRole("status")).toHaveText("Listening");
  await expect.poll(() => relay.ready).toMatchObject({ type: "ready", resumed: false, max_s: interview.limits.max_s });
  expect(relay.sent).toEqual([]);
  await expect.poll(() => relay.audioUp).toBeGreaterThan(0);
  await expect.poll(() => relay.audioDown).toBeGreaterThan(0);

  const prompt = page.waitForEvent("dialog", { timeout: 5_000 });
  await page.evaluate(() => { setTimeout(() => window.location.reload(), 0); });
  const confirmation = await prompt;
  await confirmation.dismiss();
  expect(confirmation.type()).toBe("beforeunload");
  await expect(page.getByRole("status")).toHaveText("Listening");

  // The real API refunds calls under 30s and refuses their session link.
  // Await connected time without advancing the browser or relay clock.
  await expect.poll(async () => {
    const text = await page.getByLabel("Elapsed time", { exact: true }).innerText();
    const [minutes, seconds] = text.split("/")[0].trim().split(":").map(Number);
    return minutes * 60 + seconds;
  }, { timeout: 40_000, message: "The live recorder passes the API's 30-second refund threshold" }).toBeGreaterThanOrEqual(31);

  const end = page.waitForResponse((r) => r.url().endsWith(`/v1/interviews/${interview.interview_id}/end`));
  const sessionCreation = page.waitForResponse((r) => r.url().endsWith("/v1/sessions") && r.request().method() === "POST");
  const sessionDetail = page.waitForResponse((r) => /\/v1\/sessions\/[^/]+$/.test(r.url()) && r.request().method() === "GET" && r.ok());
  const uploadComplete = page.waitForResponse((r) => /\/v1\/sessions\/[^/]+\/audio\/complete$/.test(r.url()));
  const goalSaved = page.waitForResponse((r) => /\/v1\/sessions\/[^/]+\/rating$/.test(r.url()) && r.request().method() === "PUT");
  await page.getByRole("button", { name: "End interview", exact: true }).click();
  const endResponse = await end;
  expect(endResponse.ok()).toBe(true);
  const ended = await endResponse.json();
  expect(ended.state).toBe("ended");
  expect(ended.duration_s).toBeGreaterThanOrEqual(30);
  await expect.poll(() => relay.closed).toBe(true);
  expect(relay.sent).toEqual(["end"]);
  expect(relay.connections).toBe(1);
  expect(relay.received).not.toContain("error");

  const linkedResponse = await sessionCreation;
  expect(linkedResponse.ok()).toBe(true);
  const { session } = await linkedResponse.json();
  await expect(page).toHaveURL(new RegExp(`/sessions/${session.id}$`));
  const detail = await (await sessionDetail).json();
  expect(detail.interview_id).toBe(interview.interview_id);
  expect(detail.free_run).toBe(true);
  expect((await uploadComplete).ok()).toBe(true);
  const goalResponse = await goalSaved;
  expect(goalResponse.ok()).toBe(true);
  expect(new URL(goalResponse.url()).pathname).toBe(`/v1/sessions/${session.id}/rating`);
  const ratingResponse = await api(page, `/sessions/${session.id}/rating`);
  expect(ratingResponse.ok()).toBe(true);
  const rating = await ratingResponse.json();
  expect(rating).toMatchObject({ final: { no_rating: true } });
  expect(rating.final.card.change_goal.trim().length).toBeGreaterThan(0);

  const finalUsage = page.waitForResponse((r) => r.url().endsWith("/v1/usage") && r.ok());
  await accountMenu(page, "Settings");
  const after = await (await finalUsage).json();
  expect(after.interview.month.used).toBe(before.interview.month.used + 1);
  expect(after.eval.month.used).toBe(before.eval.month.used);
  await expect(page.getByRole("region", { name: "Usage", exact: true })).toContainText(
    `Interviews: ${after.interview.month.cap - 1} of ${after.interview.month.cap} left this month`,
  );
  expect(errors).toEqual([]);
  expect(await csp.all()).toEqual([]);
  await testInfo.attach("real-voice-relay", {
    body: JSON.stringify({ relay, duration_s: ended.duration_s, sessionLinked: detail.interview_id === interview.interview_id, before, after }),
    contentType: "application/json",
  });
});
