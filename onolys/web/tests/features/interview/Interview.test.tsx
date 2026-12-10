/**
 * Interview: landing cards, picker, live page, End -> upload -> session, warn toast, reconnect, discard.
 * MSW serves exact HTTP and WebSocket responses; only browser audio devices use a jsdom stand-in.
 */
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { track } from "@/app/analytics";
import { apiBaseUrl } from "@/api/client";
import type { components, operations } from "@/api/schema";
import { server } from "tests/helpers/server";
import { me, respond, sessionDetail, uploadLimits, usage } from "tests/helpers/api";
import { socket } from "tests/helpers/socket";
import { statusDoc, statusSource } from "tests/helpers/statusSource";
import { clearJobs, getJob } from "@/features/upload/uploader";
import { here, renderApp, uidForEmail } from "tests/helpers/renderApp";

vi.mock(import("@/app/analytics"), async (load) => ({ ...await load(), track: vi.fn() }));
beforeEach(() => vi.mocked(track).mockClear());

const engines: FakeEngine[] = [];
class FakeEngine {
  started = false;
  closed = false;
  played = 0;
  flushed = 0;
  stopped = 0;
  paused = 0;
  resumed = 0;
  mimeType = "audio/webm";
  onCaptureFrame: (f: ArrayBuffer) => void;
  constructor(o: { onCaptureFrame: (f: ArrayBuffer) => void }) {
    this.onCaptureFrame = o.onCaptureFrame;
    engines.push(this);
  }
  async start() {
    if (micGate) await micGate;
    if (slowMic) await new Promise((r) => setTimeout(r, 50));
    if (denyMic) throw new Error("denied");
    this.started = true;
  }
  playPcm24k() {
    this.played++;
  }
  flush() {
    this.flushed++;
  }
  pauseRecording() {
    this.paused++;
  }
  resumeRecording() {
    this.resumed++;
  }
  async stopRecording() {
    this.stopped++;
    return new Blob(["abc"], { type: "audio/webm;codecs=opus" });
  }
  close() {
    this.closed = true;
  }
}
let denyMic = false;
let slowMic = false;
let micGate: Promise<void> | null = null;
vi.mock("@/features/interview/audio/engine", () => ({ createAudioEngine: (o: { onCaptureFrame: (f: ArrayBuffer) => void }) => new FakeEngine(o) }));

type Schemas = components["schemas"];
const BASE = apiBaseUrl();
const IID = "iv_practice";
const SID = "s_practice";
const VOICE_URL = `wss://voice.example.test/v1/voice/${IID}`;
const AT = "2026-01-01T00:00:00Z";
const RELAY_LINK = socket(VOICE_URL);
const GOAL = "Book the follow-up visit";
const SCENARIOS: Schemas["ScenarioList"] = {
  scenarios: [
    { id: "sc_first", title: "First visit", summary: "A first visit", difficulty: "easy", language: "en-US", voice: "Kore" },
    { id: "sc_reluctant_patient", title: "Reluctant patient", summary: "Discuss a follow-up visit", difficulty: "medium", language: "en-US", voice: "Leda" },
  ],
  voices: ["Kore", "Leda", "Puck", "Charon", "Fenrir", "Aoede", "Orus", "Zephyr", "Achird"],
};
const INTERVIEW: Schemas["InterviewResponse"] = {
  interview_id: IID, state: "created", scenario: SCENARIOS.scenarios[1]!,
  voice: "Leda", voice_url: VOICE_URL, limits: { max_s: 600, warn_s: 480 }, duration_s: 0,
};
const EMPTY_LIST: Schemas["SessionList"] = { items: [] };
const CLIENT = { recorder_mime: "audio/webm", audio_engine: "worklet-pcm16@1" };
const FINAL_GOAL = { final: true, no_rating: true, card: { change_goal: GOAL } };
const apiCalls: { method: string; path: string; body: unknown }[] = [];
const relayInputs: (string | ArrayBuffer | ArrayBufferView<ArrayBuffer> | Blob)[] = [];
const relayClients: { url: string; send(data: string | ArrayBuffer): void; close(code?: number): void }[] = [];
let activeRender: Awaited<ReturnType<typeof renderApp>> | undefined;
let completedUploads = 0;

function errorResponse(status: number, code: Schemas["ErrorDetailModel"]["code"], extra: Partial<Schemas["ErrorDetailModel"]> = {}) {
  const body: Schemas["ErrorResponse"] = { status, message: "private error", request_id: "r", details: [{ code, message: "private error", ...extra }] };
  return HttpResponse.json(body, { status });
}

/** Exact picker snapshot. A start response reserves one unit; its following usage snapshot is independent. */
function picker({ capped = false, voice = "Leda" } = {}) {
  const available = usage({ eval: { month: { used: 0, cap: 20, resets_at: AT } }, interview: { month: { used: 0, cap: capped ? 0 : 5, resets_at: AT } } });
  server.use(
    respond.me(me()),
    respond.usage(available),
    http.get(`${BASE}/scenarios`, () => HttpResponse.json(SCENARIOS)),
    http.get(`${BASE}/interviews/${IID}`, () => HttpResponse.json({ ...INTERVIEW, voice } satisfies Schemas["InterviewResponse"])),
    http.post(`${BASE}/interviews`, async ({ request }) => {
      apiCalls.push({ method: "POST", path: "/interviews", body: await request.json() });
      return HttpResponse.json({ ...INTERVIEW, voice } satisfies Schemas["InterviewResponse"], { status: 201 });
    }, { once: true }),
    respond.usage(available, { once: true }),
  );
}

function spentUsage() {
  server.use(respond.usage(usage({ interview: { month: { used: 1, cap: 5, resets_at: AT } } })));
}

/** Vendor interception of a single exact relay URL: ready after the handshake, close after explicit end. */
function relay() {
  server.use(RELAY_LINK.addEventListener("connection", ({ client }) => {
    const resumed = relayClients.length > 0;
    relayClients.push({ url: client.url.toString(), send: (data) => client.send(data), close: (code = 1000) => client.close(code) });
    client.addEventListener("open", () => {
      client.send(JSON.stringify({ type: "ready", resumed, elapsed_s: 0, max_s: 600, warn_s: 480 }));
    });
    client.addEventListener("message", ({ data }) => {
      relayInputs.push(data);
      if (typeof data !== "string") return;
      const frame = JSON.parse(data) as { type: string };
      if (frame.type === "end") client.close(1000);
    });
  }));
}

/** Register only the requested end result; the request is captured instead of maintaining interview state. */
function endResponse(state: "ended" | "abandoned" = "ended", gate?: Promise<void>) {
  server.use(http.post(`${BASE}/interviews/${IID}/end`, async ({ request }) => {
    apiCalls.push({ method: "POST", path: `/interviews/${IID}/end`, body: await request.json() });
    await gate;
    return HttpResponse.json({ ...INTERVIEW, state } satisfies Schemas["InterviewResponse"]);
  }));
}

/** Page-level End contract, signed XHR transport and independent destination snapshot. */
function evaluation(goal: string | null = GOAL, goalSubmitted = true) {
  endResponse();
  const created: Schemas["CreateSessionResponse"] = { session: { id: SID, status: "created" } };
  const draft: Schemas["RatingView"] = { draft: goal == null ? null : { card: { change_goal: goal }, updated_at: AT }, final: null };
  const saved: Schemas["RatingSaved"] = { final: true, no_rating: true, has_rating: false, updated_at: AT };
  const target: Schemas["AudioUploadResponse"] = { upload_id: "recording", upload_url: "https://uploads.example.test/practice", required_headers: { "Content-Type": "audio/webm" } };
  const completed: operations["completeAudioUpload"]["responses"][202]["content"]["application/json"] = { session: { id: SID, status: "validating" } };
  const cors = { "Access-Control-Allow-Origin": window.location.origin };
  const capture = async (request: Request, path: string) => { apiCalls.push({ method: request.method, path, body: await request.json() }); };
  statusSource.emit(SID, statusDoc({ uid: UID, state: "uploading", rating_submitted: goalSubmitted }));
  server.use(
    respond.uploadLimits(uploadLimits()),
    http.post(`${BASE}/sessions`, async ({ request }) => { await capture(request, "/sessions"); return HttpResponse.json(created, { status: 201 }); }, { once: true }),
    http.get(`${BASE}/sessions/${SID}/rating`, () => { apiCalls.push({ method: "GET", path: `/sessions/${SID}/rating`, body: null }); return HttpResponse.json(draft); }),
    http.put(`${BASE}/sessions/${SID}/rating`, async ({ request }) => { await capture(request, `/sessions/${SID}/rating`); return HttpResponse.json(saved); }, { once: true }),
    http.post(`${BASE}/sessions/${SID}/audio`, async ({ request }) => { await capture(request, `/sessions/${SID}/audio`); return HttpResponse.json(target); }),
    http.options(target.upload_url, () => new HttpResponse(null, { status: 204, headers: { ...cors, "Access-Control-Allow-Methods": "PUT", "Access-Control-Allow-Headers": "content-type" } })),
    http.put(target.upload_url, async ({ request }) => {
      expect([...new Uint8Array(await request.arrayBuffer())]).toEqual([97, 98, 99]);
      expect(request.headers.get("content-type")).toBe("audio/webm");
      return new HttpResponse(null, { status: 200, headers: cors });
    }),
    http.post(`${BASE}/sessions/${SID}/audio/complete`, () => { completedUploads++; return HttpResponse.json(completed, { status: 202 }); }, { once: true }),
    respond.sessionDetail(SID, sessionDetail({ id: SID, status: "uploading", title: "Practice", interview_id: IID })),
  );
}

async function arrived(router: Parameters<typeof here>[0]) {
  await waitFor(() => expect(here(router)).toBe(`/sessions/${SID}`));
  await main().findByRole("heading", { name: "Session - Practice" });
  await waitFor(() => expect(completedUploads).toBe(1));
  const job = getJob(SID);
  if (job) await waitFor(() => expect(job.getState().phase).toBe("done"));
  // The destination receives its own explicit document after the signed transport completes.
  act(() => statusSource.emit(SID, statusDoc({ uid: UID, state: "validating", rating_submitted: true })));
  await main().findByText("Checking audio");
  await waitFor(() => expect(activeRender!.queryClient.isFetching()).toBe(0));
}

async function open(path = "/interviews/new", options: { capped?: boolean; voice?: string } = {}) {
  if (path === "/" || path === "/interviews/new") picker(options);
  else server.use(respond.usage(usage()));
  if (path !== "/sessions") server.use(http.get(`${BASE}/sessions`, () => HttpResponse.json(EMPTY_LIST)));
  const rendered = await renderApp(path, { user: USER });
  activeRender = rendered;
  await waitFor(() => expect(rendered.queryClient.isFetching()).toBe(0));
  return rendered;
}

const UID = uidForEmail("rater@clinic.org");
const USER = { email: "rater@clinic.org", verified: true };
const main = () => within(screen.getByRole("main"));

beforeEach(() => {
  denyMic = false;
  slowMic = false;
  micGate = null;
  engines.length = 0;
  relayInputs.length = 0;
  relayClients.length = 0;
  apiCalls.length = 0;
  completedUploads = 0;
  activeRender = undefined;
  clearJobs();
});
afterEach(async () => {
  try {
    if (activeRender) await waitFor(() => expect(activeRender!.queryClient.isFetching()).toBe(0));
  } finally {
    clearJobs();
    server.events.removeAllListeners();
    vi.restoreAllMocks();
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  }
});

/** Picker -> live page, started and connected (relay `ready` received). */
async function startLive(u: ReturnType<typeof userEvent.setup>, router: Parameters<typeof here>[0]) {
  relay();
  spentUsage();
  await u.click(await main().findByRole("radio", { name: /Reluctant patient/ }));
  await u.click(main().getByRole("button", { name: "Start interview" }));
  await waitFor(() => expect(here(router)).toMatch(/^\/interviews\/iv_/));
  const begin = await main().findByRole("button", { name: "Start talking" });
  expect(begin).toHaveAttribute("data-track", "interview_begin");
  await u.click(begin);
  await waitFor(() => expect(relayClients).toHaveLength(1));
  await waitFor(() => expect(main().getByText("Listening")).toBeInTheDocument());
  return here(router).split("/")[2]!;
}

describe("landing cards", () => {
  it("shows both cards with usage, the interview card linking to the picker", async () => {
    const u = userEvent.setup();
    const { router } = await open("/");
    const interviewCard = within(await main().findByRole("region", { name: /Practise with an AI client/ }));
    expect(await interviewCard.findByRole("group", { name: "5 of 5 left this month" })).toHaveTextContent("5/5");
    expect(interviewCard.queryByText(/this month/)).toBeNull();
    const rate = within(main().getByRole("region", { name: "Code a recording" }));
    expect(rate.getByRole("group", { name: "20 of 20 left this month" })).toHaveTextContent("20/20");
    expect(rate.getByRole("link", { name: "New session" })).toHaveAttribute("href", "/sessions/new");
    expect(rate.getByRole("link", { name: "New session" })).toHaveAttribute("data-track", "new_session");
    const startInterview = interviewCard.getByRole("link", { name: "Start AI Interview" });
    expect(startInterview).toHaveAttribute("data-track", "start_interview");
    await u.click(startInterview);
    expect(here(router)).toBe("/interviews/new");
  });

  it.each([
    ["month", { interview: { month: 0 } }, /this month's AI interview limit\. It resets on .+2026/],
  ])("disables Start AI Interview at the %s cap with the period message", async (_n, _caps, text) => {

    await open("/", { capped: true });
    const btn = await main().findByRole("button", { name: "Start AI Interview" });
    expect(btn).toBeDisabled();
    expect(main().queryByRole("link", { name: "Start AI Interview" })).toBeNull();
    expect(main().getByText(text)).toBeInTheDocument();
  });

  it("tags AI sessions in the list", async () => {
    server.use(
      http.get(`${BASE}/sessions`, () =>
        HttpResponse.json({
          items: [
            { id: "a", title: "Practice", status: "report_ready", created_at: "2026-11-18T10:00:00Z", latest_report_version: null, error_code: null, interview_id: "iv1" },
            { id: "b", title: "Recorded", status: "report_ready", created_at: "2026-11-18T10:00:00Z", latest_report_version: null, error_code: null, interview_id: null },
          ],
        } satisfies Schemas["SessionList"]),
      ),
    );
    await open("/sessions");
    const row = (await main().findByRole("link", { name: "Practice" })).closest("li") as HTMLElement;
    expect(within(row).getByText("AI interview")).toBeInTheDocument();
    expect(within((main().getByRole("link", { name: "Recorded" })).closest("li") as HTMLElement).queryByText("AI interview")).toBeNull();
  });
});

describe("picker", () => {
  it("offers every voice with the default preselected, a headphone tip and a mic check", async () => {
    const u = userEvent.setup();
    const track = { stop: vi.fn() };
    vi.stubGlobal("navigator", { ...navigator, mediaDevices: { getUserMedia: vi.fn(async () => ({ getTracks: () => [track] })) } });
    await open();
    const voice = (await main().findByLabelText("Voice")) as HTMLSelectElement;
    expect(voice.value).toBe("Kore");
    expect(within(voice).getAllByRole("option")).toHaveLength(9);
    expect(main().getByText(/Use headphones/)).toBeInTheDocument();
    await u.click(main().getByRole("button", { name: "Test microphone" }));
    expect(await main().findByText("Microphone works.")).toBeInTheDocument();
    expect(track.stop).toHaveBeenCalled();
  });

  it("preselects the selected scenario's voice, follows scenario changes, and always sends voice", async () => {
    const u = userEvent.setup();
    const bodies: string[] = [];
    const realFetch = globalThis.fetch;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      if (input instanceof Request && input.method === "POST" && input.url.endsWith("/interviews")) bodies.push(await input.clone().text());
      return realFetch(input, init);
    });
    const { router } = await open();
    const voice = (await main().findByLabelText("Voice")) as HTMLSelectElement;
    expect(voice.value).toBe("Kore"); // first scenario's voice
    await u.click(main().getByRole("radio", { name: /Reluctant patient/ }));
    expect(voice.value).toBe("Leda");
    await u.click(main().getByRole("button", { name: "Start interview" }));
    await waitFor(() => expect(here(router)).toMatch(/^\/interviews\/iv_/));
    expect(JSON.parse(bodies[0]!)).toMatchObject({ scenario_id: "sc_reluctant_patient", voice: "Leda" });
    vi.restoreAllMocks();
  });

  it("explains a denied microphone", async () => {
    const u = userEvent.setup();
    vi.stubGlobal("navigator", { ...navigator, mediaDevices: { getUserMedia: vi.fn(async () => Promise.reject(new Error("no"))) } });
    await open();
    await u.click(await main().findByRole("button", { name: "Test microphone" }));
    expect(await main().findByRole("alert")).toHaveTextContent(/couldn't use your microphone/);
  });

  it("starts with the chosen voice and spends a unit", async () => {
    const u = userEvent.setup();
    const { router } = await open("/interviews/new", { voice: "Puck" });
    spentUsage();
    await u.selectOptions(await main().findByLabelText("Voice"), "Puck");
    await u.click(main().getByRole("button", { name: "Start interview" }));
    await waitFor(() => expect(here(router)).toMatch(/^\/interviews\/iv_/));
    expect(apiCalls).toContainEqual({ method: "POST", path: "/interviews", body: { scenario_id: "sc_first", voice: "Puck" } });
    await waitFor(() => expect(activeRender!.queryClient.isFetching()).toBe(0));
    expect(here(router)).toBe(`/interviews/${IID}`);
    expect(track).toHaveBeenCalledExactlyOnceWith("interview_create", { outcome: "success" });
    expect(activeRender!.queryClient.getQueryData<Schemas["Usage"]>(["usage"])?.interview.month.used).toBe(1);
  });

  it("tracks a failed interview start with the approved reason", async () => {
    const u = userEvent.setup();
    await open("/interviews/new");
    server.use(http.post(`${BASE}/interviews`, () => errorResponse(503, "upstream_unavailable")));
    await u.click(await main().findByRole("radio", { name: /Reluctant patient/ }));
    await u.click(main().getByRole("button", { name: "Start interview" }));
    await main().findByRole("alert");
    expect(track).toHaveBeenCalledExactlyOnceWith("interview_create", { outcome: "error", reason: "upstream" });
  });

  it("is blocked at the interview cap", async () => {
    await open("/interviews/new", { capped: true });
    expect(await main().findByRole("button", { name: "Start interview" })).toBeDisabled();
    expect(main().getByText(/this month's AI interview limit/)).toBeInTheDocument();
  });
});

describe("live interview", () => {
  it("runs picker -> live -> End -> upload -> session page with the linked change goal", async () => {
    evaluation();
    const u = userEvent.setup();
    const { router } = await open();
    const iid = await startLive(u, router);
    const connection = relayClients[0]!;
    act(() => connection.send(new ArrayBuffer(960)));
    await waitFor(() => expect(engines[0]!.played).toBe(1));
    engines[0]!.onCaptureFrame(new ArrayBuffer(640));
    await waitFor(() => expect(relayInputs.filter((frame) => typeof frame !== "string")).toHaveLength(1));

    await u.click(main().getByRole("button", { name: "End interview" }));
    await arrived(router);
    const sid = here(router).split("/")[2]!;

    expect(sid).toBe(SID);
    expect(apiCalls).toContainEqual({ method: "POST", path: "/sessions", body: { interview_id: iid, client: CLIENT } });
    expect(apiCalls).toContainEqual({ method: "POST", path: `/interviews/${iid}/end`, body: { discard: false, client: CLIENT } });
    expect(engines[0]!.stopped).toBe(1);
    expect(engines[0]!.closed).toBe(true);
    expect(apiCalls).toContainEqual({ method: "PUT", path: `/sessions/${SID}/rating`, body: FINAL_GOAL });
    expect(screen.queryByLabelText("Change goal")).not.toBeInTheDocument();
    expect(relayInputs.map((frame) => typeof frame === "string" ? JSON.parse(frame).type : "audio")).toEqual(["audio", "end"]);
    expect(activeRender!.queryClient.getQueryData<Schemas["Usage"]>(["usage"])?.interview.month.used).toBe(1);
    expect(apiCalls).toContainEqual({ method: "POST", path: `/sessions/${SID}/audio`, body: { content_type: "audio/webm", size_bytes: 3, filename_ext: "webm" } });
  });

  it("End order: create session, read draft, PUT final no-rating goal, then upload", async () => {
    evaluation();
    const calls: string[] = [];
    const puts: unknown[] = [];
    server.events.on("request:start", ({ request }) => {
      const u = new URL(request.url);
      const path = u.pathname.replace(/^\/v1/, "").replace(/\/(s|iv)_[^/]+/g, "/:id");
      calls.push(`${request.method} ${path}`);
      if (request.method === "PUT" && path.endsWith("/rating")) void request.clone().json().then((b) => puts.push(b));
    });
    const u = userEvent.setup();
    const { router } = await open();
    await startLive(u, router);
    await u.click(main().getByRole("button", { name: "End interview" }));
    await arrived(router);
    server.events.removeAllListeners();
    const order = calls.filter((c) => /\/sessions$|\/rating$|\/audio$/.test(c));
    expect(order.slice(0, 4)).toEqual(["POST /sessions", "GET /sessions/:id/rating", "PUT /sessions/:id/rating", "POST /sessions/:id/audio"]);
    expect(puts).toEqual([{ final: true, no_rating: true, card: { change_goal: "Book the follow-up visit" } }]);
  });

  it("tolerates 409 rating_final on the goal PUT and goes on to upload", async () => {
    evaluation();
    let puts = 0;
    server.use(
      http.put(`${BASE}/sessions/${SID}/rating`, () => {
        puts++;
        return errorResponse(409, "rating_final");
      }),
    );
    const u = userEvent.setup();
    const { router } = await open();
    await startLive(u, router);
    await u.click(main().getByRole("button", { name: "End interview" }));
    await arrived(router);
    expect(puts).toBe(1);
  });

  it.each([null, GOAL])("stops before registering an upload if the scenario goal is missing or invalid (%s)", async (goal) => {
    evaluation(goal, false);
    if (goal != null) {
      server.use(http.put(`${BASE}/sessions/${SID}/rating`, () =>
        errorResponse(422, "rating_invalid", { issue: "too_long" }), { once: true }));
    }
    const u = userEvent.setup();
    const { router } = await open();
    const iid = await startLive(u, router);
    await u.click(main().getByRole("button", { name: "End interview" }));
    expect(await main().findByText("This interview needs a valid change goal before its recording can be uploaded.")).toBeInTheDocument();
    expect(here(router)).toBe(`/interviews/${iid}`);
    expect(main().getByRole("button", { name: "Try again" })).toBeEnabled();
    expect(getJob(SID)).toBeUndefined();
    expect(completedUploads).toBe(0);
    expect(apiCalls.some(({ path }) => path === `/sessions/${SID}/audio`)).toBe(false);
    expect(vi.mocked(track).mock.calls.filter(([name]) => name === "interview_finish")).toEqual([
      ["interview_finish", { action: "evaluate", outcome: "error", reason: "invalid_input" }],
    ]);
  });

  it("resume after a failed upload tolerates 409 rating_final on the PUT", async () => {
    evaluation();
    server.use(
      http.post(`${BASE}/sessions/${SID}/audio`, () => errorResponse(500, "internal_error"), { once: true }),
      http.put(`${BASE}/sessions/${SID}/rating`, () => errorResponse(409, "rating_final"), { once: true }),
    );
    const u = userEvent.setup();
    const { router } = await open();
    await startLive(u, router);
    await u.click(main().getByRole("button", { name: "End interview" }));
    // first End: PUT done, audio failed -> still on the interview page; retry
    const retry = await screen.findByRole("button", { name: "Try again" });
    await u.click(retry);
    await arrived(router);
  });

  it("shows the warning toast at warn_s and auto-Ends at the limit", async () => {
    evaluation();
    const u = userEvent.setup();
    const { router } = await open();
    await startLive(u, router);
    act(() => relayClients[0]!.send(JSON.stringify({ type: "warn", elapsed_s: 480 })));
    expect(await main().findByTestId("warn-toast")).toHaveTextContent(/2 minutes left/);
    act(() => relayClients[0]!.send(JSON.stringify({ type: "time_up" })));
    await main().findByText("Time's up. Wrapping up…");
    act(() => relayClients[0]!.close(1000));
    await arrived(router);
    expect(apiCalls).toContainEqual({ method: "POST", path: "/sessions", body: { interview_id: IID, client: CLIENT } });
  });

  it("shows reconnecting after a drop, retries the same url, and keeps the recorder running", async () => {
    const u = userEvent.setup();
    const { router } = await open();
    await startLive(u, router);
    const first = relayClients[0]!;
    act(() => first.close(1011));
    expect(await main().findByText(/Reconnecting/)).toBeInTheDocument();
    await waitFor(() => expect(relayClients).toHaveLength(2), { timeout: 3000 });
    expect(relayClients[1]!.url).toBe(first.url);
    await waitFor(() => expect(main().queryByText(/Reconnecting/)).toBeNull());
    expect(await main().findByText("Listening")).toBeInTheDocument();
    expect(engines).toHaveLength(1);
    expect(engines[0]!.closed).toBe(false);
    expect(engines[0]!.stopped).toBe(0);
    // only connected time is recorded: paused on the drop, resumed on `ready{resumed:true}` (resume is called on every ready: initial + reconnect; a no-op unless paused)
    expect(engines[0]!.paused).toBe(1);
    expect(engines[0]!.resumed).toBe(2);
  });

  it("flushes queued AI audio on interrupted", async () => {
    const u = userEvent.setup();
    const { router } = await open();
    await startLive(u, router);
    act(() => relayClients[0]!.send(JSON.stringify({ type: "interrupted" })));
    await waitFor(() => expect(engines[0]!.flushed).toBe(1));
  });

  it("explains a denied microphone and stays on the start screen", async () => {
    denyMic = true;
    relay();
    const u = userEvent.setup();
    const { router } = await open();
    await u.click(await main().findByRole("radio", { name: /Reluctant patient/ }));
    await u.click(main().getByRole("button", { name: "Start interview" }));
    await waitFor(() => expect(here(router)).toMatch(/^\/interviews\/iv_/));
    await u.click(await main().findByRole("button", { name: "Start talking" }));
    expect(await main().findByRole("alert")).toHaveTextContent(/couldn't use your microphone/);
    expect(relayClients).toHaveLength(0);
  });
});

describe("discard and leave prompt", () => {
  it("Discard abandons the interview, uploads nothing, creates no session and returns to /sessions", async () => {
    endResponse("abandoned");
    server.use(http.get(`${BASE}/sessions`, () => HttpResponse.json(EMPTY_LIST)));
    const u = userEvent.setup();
    const { router } = await open();
    const iid = await startLive(u, router);
    vi.mocked(track).mockClear();
    await u.click(main().getByRole("button", { name: "Discard" }));
    await waitFor(() => expect(here(router)).toBe("/sessions"));
    expect(apiCalls).toContainEqual({ method: "POST", path: `/interviews/${iid}/end`, body: { discard: true } });
    expect(apiCalls.filter((call) => call.path === "/sessions")).toHaveLength(0);
    expect(track).toHaveBeenCalledExactlyOnceWith("interview_finish", { action: "discard", outcome: "success" });
    expect(engines[0]!.stopped).toBe(0);
    expect(engines[0]!.closed).toBe(true);
  });

  it("tracks a failed discard without exposing the interview or error", async () => {
    const u = userEvent.setup();
    const { router } = await open();
    const iid = await startLive(u, router);
    vi.mocked(track).mockClear();
    server.use(http.post(`${BASE}/interviews/${iid}/end`, () => errorResponse(500, "internal_error")));
    await u.click(main().getByRole("button", { name: "Discard" }));
    await waitFor(() => expect(track).toHaveBeenCalledExactlyOnceWith("interview_finish", { action: "discard", outcome: "error", reason: "upstream" }));
    expect(here(router)).toBe(`/interviews/${iid}`);
  });

  it("leaving mid-interview asks first: Keep talking stays, Discard leaves without a session", async () => {
    endResponse("abandoned");
    server.use(http.get(`${BASE}/sessions`, () => HttpResponse.json(EMPTY_LIST)));
    const u = userEvent.setup();
    const { router } = await open();
    const iid = await startLive(u, router);
    await act(() => router.navigate("/settings"));
    const dialog = await screen.findByRole("alertdialog");
    await u.click(within(dialog).getByRole("button", { name: "Keep talking" }));
    expect(here(router)).toBe(`/interviews/${iid}`);
    expect(screen.queryByRole("alertdialog")).toBeNull();

    await act(() => router.navigate("/settings"));
    await u.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Discard" }));
    await waitFor(() => expect(here(router)).toBe("/settings"));
    expect(apiCalls).toContainEqual({ method: "POST", path: `/interviews/${iid}/end`, body: { discard: true } });
    expect(apiCalls.filter((call) => call.path === "/sessions")).toHaveLength(0);
  });

  it("Keep talking returns focus to the element focused before the prompt", async () => {
    const u = userEvent.setup();
    const { router } = await open();
    await startLive(u, router);
    const opener = main().getByRole("button", { name: "Discard" });
    opener.focus();
    await act(() => router.navigate("/settings"));
    const dialog = await screen.findByRole("alertdialog");
    await u.click(within(dialog).getByRole("button", { name: "Keep talking" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    await waitFor(() => expect(opener).toHaveFocus());
  });

  it("Settings from the account menu: Keep talking returns focus to the account menu trigger", async () => {
    const u = userEvent.setup();
    const { router } = await open();
    await startLive(u, router);
    const trigger = screen.getByRole("button", { name: "Account menu" });
    await u.click(trigger);
    await u.click(await screen.findByRole("menuitem", { name: "Settings" }));
    const dialog = await screen.findByRole("alertdialog");
    await u.click(within(dialog).getByRole("button", { name: "Keep talking" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    await waitFor(() => expect(trigger).toHaveFocus());
  });

  it("falls back to the page heading when the opener is gone", async () => {
    const u = userEvent.setup();
    const { router } = await open();
    await startLive(u, router);
    const gone = document.createElement("button");
    main().getByRole("button", { name: "Discard" }).parentElement!.appendChild(gone);
    gone.focus();
    await act(() => router.navigate("/settings"));
    await screen.findByRole("alertdialog");
    gone.remove();
    await u.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    await waitFor(() => expect(screen.getByRole("main").querySelector("h1")).toHaveFocus());
  });

  it("Escape also returns focus to the opener", async () => {
    const u = userEvent.setup();
    const { router } = await open();
    await startLive(u, router);
    const opener = main().getByRole("button", { name: "Discard" });
    opener.focus();
    await act(() => router.navigate("/settings"));
    await screen.findByRole("alertdialog");
    await u.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    await waitFor(() => expect(opener).toHaveFocus());
  });

  it("Keep talking and Escape are disabled while Discard is in flight, so the leave still proceeds", async () => {
    let release!: () => void;
    const gate = new Promise<void>((r) => (release = r));
    endResponse("abandoned", gate);
    const u = userEvent.setup();
    const { router } = await open();
    const iid = await startLive(u, router);
    await act(() => router.navigate("/settings"));
    const dialog = within(await screen.findByRole("alertdialog"));
    await u.click(dialog.getByRole("button", { name: "Discard" }));
    expect(dialog.getByRole("button", { name: "Keep talking" })).toBeDisabled();
    await u.keyboard("{Escape}");
    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
    release();
    await waitFor(() => expect(here(router)).toBe("/settings"));
    expect(iid).toMatch(/^iv_/);
  });

  it("leaving with Evaluate what I have ends, uploads and opens the session", async () => {
    evaluation();
    const u = userEvent.setup();
    const { router } = await open();
    const iid = await startLive(u, router);
    await act(() => router.navigate("/settings"));
    await u.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Evaluate what I have" }));
    await arrived(router);
    expect(apiCalls).toContainEqual({ method: "POST", path: "/sessions", body: { interview_id: iid, client: CLIENT } });
  });
});

describe("leaving ends the interview", () => {
  it("warns on tab close/reload while live", async () => {
    const u = userEvent.setup();
    const { router } = await open();
    await startLive(u, router);
    const ev = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(ev);
    expect(ev.defaultPrevented).toBe(true);
  });

  it("a fresh page load of a live interview shows Interview ended, ends it, and does not reconnect", async () => {
    const iid = IID;
    endResponse();
    server.use(http.get(`${BASE}/interviews/${iid}`, () => HttpResponse.json({ ...INTERVIEW, state: "live" } satisfies Schemas["InterviewResponse"])));
    await open(`/interviews/${iid}`);
    expect(await main().findByText("Interview ended")).toBeInTheDocument();
    await waitFor(() => expect(apiCalls).toContainEqual({ method: "POST", path: `/interviews/${iid}/end`, body: { discard: false } }));
    expect(main().queryByRole("button", { name: "Start talking" })).toBeNull();
    expect(relayClients).toHaveLength(0);
    expect(engines).toHaveLength(0);
  });

  it("Back to your sessions on the ended page goes to /sessions", async () => {
    const u = userEvent.setup();
    endResponse();
    server.use(http.get(`${BASE}/interviews/${IID}`, () => HttpResponse.json({ ...INTERVIEW, state: "live" } satisfies Schemas["InterviewResponse"])));
    const { router } = await open(`/interviews/${IID}`);
    await waitFor(() => expect(apiCalls).toHaveLength(1));
    await u.click(await main().findByRole("link", { name: "Back to your sessions" }));
    await waitFor(() => expect(here(router)).toBe("/sessions"));
  });

  it("Back to your sessions on the load-error card goes to /sessions", async () => {
    const u = userEvent.setup();
    server.use(http.get(`${BASE}/interviews/iv_nope`, () => errorResponse(404, "not_found")));
    const { router } = await open("/interviews/iv_nope");
    await u.click(await main().findByRole("link", { name: "Back to your sessions" }));
    await waitFor(() => expect(here(router)).toBe("/sessions"));
  });

  it("Not now on the pre-start page goes to /new", async () => {
    const u = userEvent.setup();
    const { router } = await open();
    await u.click(await main().findByRole("radio", { name: /Reluctant patient/ }));
    await u.click(main().getByRole("button", { name: "Start interview" }));
    await waitFor(() => expect(here(router)).toMatch(/^\/interviews\/iv_/));
    await u.click(await main().findByRole("link", { name: "Not now" }));
    await waitFor(() => expect(here(router)).toBe("/new"));
  });

  it("Cancel on the scenario picker goes to /new", async () => {
    const u = userEvent.setup();
    const { router } = await open();
    await u.click(await main().findByRole("link", { name: "Cancel" }));
    await waitFor(() => expect(here(router)).toBe("/new"));
  });

  it("double Start talking makes one engine and one socket", async () => {
    slowMic = true;
    relay();
    const u = userEvent.setup();
    const { router } = await open();
    await u.click(await main().findByRole("radio", { name: /Reluctant patient/ }));
    await u.click(main().getByRole("button", { name: "Start interview" }));
    await waitFor(() => expect(here(router)).toMatch(/^\/interviews\/iv_/));
    await u.dblClick(await main().findByRole("button", { name: "Start talking" }));
    await waitFor(() => expect(relayClients).toHaveLength(1));
    expect(engines).toHaveLength(1);
  });

  it("says so when the relay ends it without time up", async () => {
    const u = userEvent.setup();
    const { router } = await open();
    await startLive(u, router);
    act(() => relayClients[0]!.close(1000));
    expect(await main().findByText(/interview has ended/i)).toBeInTheDocument();
  });

  it("auto-end failure sends exactly one request, then a manual retry succeeds", async () => {
    evaluation();
    server.use(http.post(`${BASE}/interviews/${IID}/end`, async ({ request }) => {
      apiCalls.push({ method: "POST", path: `/interviews/${IID}/end`, body: await request.json() });
      return errorResponse(500, "internal_error");
    }, { once: true }));
    const endCalls = () => apiCalls.filter((call) => call.path === `/interviews/${IID}/end`);
    const u = userEvent.setup();
    const { router } = await open();
    await startLive(u, router);
    act(() => relayClients[0]!.send(JSON.stringify({ type: "warn" })));
    act(() => relayClients[0]!.send(JSON.stringify({ type: "time_up" })));
    await main().findByText("Time's up. Wrapping up…");
    act(() => relayClients[0]!.close(1000));
    await waitFor(() => expect(endCalls()).toHaveLength(1));
    const retry = await main().findByRole("button", { name: "Try again" });
    await new Promise((r) => setTimeout(r, 300)); // a loop would keep POSTing
    expect(endCalls()).toHaveLength(1);
    expect(engines[0]!.stopped).toBe(1);
    await u.click(retry);
    await arrived(router);
    expect(endCalls()).toHaveLength(2);
    expect(engines[0]!.stopped).toBe(1); // cached recording blob reused
    expect(vi.mocked(track).mock.calls.filter(([name]) => name === "interview_finish")).toEqual([
      ["interview_finish", { action: "evaluate", outcome: "error", reason: "upstream" }],
      ["interview_finish", { action: "evaluate", outcome: "success" }],
    ]);
  });

  it("navigating away while the mic starts closes the engine and never starts the controller", async () => {
    let release!: () => void;
    micGate = new Promise<void>((r) => (release = r));
    const u = userEvent.setup();
    const { router } = await open();
    await u.click(await main().findByRole("radio", { name: /Reluctant patient/ }));
    await u.click(main().getByRole("button", { name: "Start interview" }));
    await waitFor(() => expect(here(router)).toMatch(/^\/interviews\/iv_/));
    await u.click(await main().findByRole("button", { name: "Start talking" }));
    await waitFor(() => expect(engines).toHaveLength(1));
    await act(() => router.navigate("/sessions"));
    expect(engines[0]!.closed).toBe(true);
    await act(async () => {
      release();
      await new Promise((r) => setTimeout(r, 20));
    });
    expect(engines[0]!.closed).toBe(true);
    expect(relayClients).toHaveLength(0);
  });

  it("tells the user the recording is paused while reconnecting", async () => {
    const u = userEvent.setup();
    const { router } = await open();
    await startLive(u, router);
    act(() => relayClients[0]!.close(1011));
    expect(await main().findByText(/recording is paused/i)).toBeInTheDocument();
    expect(main().queryByText(/recording continues/i)).toBeNull();
  });
});
