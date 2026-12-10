import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { act } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { track } from "@/app/analytics";
import { apiBaseUrl } from "@/api/client";
import type { components, operations } from "@/api/schema";
import { server } from "tests/helpers/server";
import { respond, sessionDetail, uploadLimits, usage } from "tests/helpers/api";
import { statusDoc, statusSource } from "tests/helpers/statusSource";
import { here, renderApp, uidForEmail } from "tests/helpers/renderApp";

import { clearJobs, getJob } from "@/features/upload/uploader";

vi.mock(import("@/app/analytics"), async (load) => ({ ...await load(), track: vi.fn() }));
beforeEach(() => vi.mocked(track).mockClear());

const USER = { email: "rater@clinic.org", verified: true };
const mp3 = () => new File([new Uint8Array(100)], "visit.mp3", { type: "audio/mpeg" });

type Schemas = components["schemas"];
const BASE = apiBaseUrl();
const SID = "new-upload-session";
const UPLOAD_LIMITS = uploadLimits({
  max_bytes: 300 * 1024 * 1024, max_duration_s: 20 * 60,
  interview_max_duration_s: 10 * 60, short_warning_s: 10 * 60,
  extensions: ["mp3", "wav", "m4a", "webm", "ogg"],
  mime_types: ["audio/mpeg", "audio/wav", "audio/mp4", "audio/webm", "audio/ogg"],
});

/** Only the form's create/save responses; callers install their own upload outcome. */
function acceptSession(id = SID, { rating = true } = {}) {
  const created: Schemas["CreateSessionResponse"] = { session: { id, status: "created" } };
  const saved: Schemas["RatingSaved"] = { final: true, no_rating: true, has_rating: false, updated_at: "2026-01-01T00:00:00Z" };
  server.use(http.post(`${BASE}/sessions`, () => HttpResponse.json(created, { status: 201 }), { once: true }));
  if (rating) server.use(http.put(`${BASE}/sessions/${id}/rating`, () => HttpResponse.json(saved), { once: true }));
}

/** The destination is an explicit snapshot, independent of requests to the form. */
function destination(id = SID, doc = statusDoc({ uid: uidForEmail(USER.email), state: "uploading", rating_submitted: true })) {
  statusSource.emit(id, doc);
  server.use(respond.sessionDetail(id, sessionDetail({ id, title: "Visit", status: doc.state === "upload_failed" ? "failed" : doc.state })));
}

function audioTarget(id = SID): Schemas["AudioUploadResponse"] {
  return { upload_url: `https://uploads.example.test/${id}`, upload_id: `upload-${id}`, required_headers: { "Content-Type": "audio/mpeg", "x-upload-check": "signed-value" } };
}

/** The real uploader still sends the File through XHR and completes through openapi-fetch. */
function audioTransport(id = SID, uploadGate?: Promise<void>) {
  const target = audioTarget(id);
  const received = vi.fn<(body: { bytes: number[]; type: string | null; signature: string | null }) => void>();
  const complete = vi.fn();
  const completed: operations["completeAudioUpload"]["responses"][202]["content"]["application/json"] = { session: { id, status: "validating" } };
  const cors = { "Access-Control-Allow-Origin": window.location.origin };
  server.use(
    http.options(target.upload_url, () => new HttpResponse(null, { status: 204, headers: {
      ...cors, "Access-Control-Allow-Methods": "PUT", "Access-Control-Allow-Headers": "content-type,x-upload-check",
    } }), { once: true }),
    http.put(target.upload_url, async ({ request }) => {
      received({ bytes: [...new Uint8Array(await request.arrayBuffer())], type: request.headers.get("content-type"), signature: request.headers.get("x-upload-check") });
      await uploadGate;
      return new HttpResponse(null, { status: 200, headers: cors });
    }, { once: true }),
    http.post(`${BASE}/sessions/${id}/audio/complete`, () => { complete(); return HttpResponse.json(completed, { status: 202 }); }, { once: true }),
  );
  return { target, received, complete };
}

function audioSuccess(id = SID, { rating = true, uploadGate }: { rating?: boolean; uploadGate?: Promise<void> } = {}) {
  acceptSession(id, { rating });
  destination(id);
  const transport = audioTransport(id, uploadGate);
  server.use(http.post(`${BASE}/sessions/${id}/audio`, () => HttpResponse.json(transport.target), { once: true }));
  return transport;
}

function transcriptSuccess(id = SID) {
  const accepted: Schemas["CreateSessionResponse"] = { session: { id, status: "awaiting_input" } };
  server.use(http.put(`${BASE}/sessions/${id}/transcript`, () => HttpResponse.json(accepted, { status: 202 }), { once: true }));
  destination(id, statusDoc({ uid: uidForEmail(USER.email), state: "running", step: "coding", transcript_ready: true, speaker_confirmed: true, rating_submitted: true }));
}

function deleteSession(id = SID) {
  server.use(http.delete(`${BASE}/sessions/${id}`, () => new HttpResponse(null, { status: 204 }), { once: true }));
}

function errorResponse(status: number, code: Schemas["ErrorDetailModel"]["code"], extra: Partial<Schemas["ErrorDetailModel"]> = {}, requestId = "r") {
  const body: Schemas["ErrorResponse"] = { status, message: "private text", request_id: requestId, details: [{ code, message: "private text", ...extra }] };
  return HttpResponse.json(body, { status });
}

let activeRender: Awaited<ReturnType<typeof renderApp>> | undefined;
let seconds = 15 * 60;
beforeEach(() => {
  clearJobs();
  activeRender = undefined;
  server.use(respond.uploadLimits(UPLOAD_LIMITS), respond.usage(usage()));
  seconds = 15 * 60;
  // jsdom never loads media metadata; a stand-in that reports `seconds`.
  vi.stubGlobal(
    "Audio",
    class {
      duration = seconds;
      onloadedmetadata: (() => void) | null = null;
      onerror: (() => void) | null = null;
      preload = "";
      set src(_: string) {
        queueMicrotask(() => this.onloadedmetadata?.());
      }
      removeAttribute() {}
    },
  );
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => {} }));
});
afterEach(async () => {
  if (activeRender) await waitFor(() => expect(activeRender!.queryClient.isFetching()).toBe(0));
  clearJobs();
  server.events.removeAllListeners();
  vi.unstubAllGlobals();
});

async function open(path = "/sessions/new") {
  const r = await renderApp(path, { user: USER });
  activeRender = r;
  await screen.findByRole("heading", { level: 1, name: "New session" });
  await waitFor(() => expect(r.queryClient.isFetching()).toBe(0));
  return r;
}

async function arrived(router: Awaited<ReturnType<typeof renderApp>>["router"], id = SID) {
  await waitFor(() => expect(here(router)).toBe(`/sessions/${id}`));
  await screen.findByRole("heading", { level: 1, name: "Session - Visit" });
  await waitFor(() => expect(activeRender!.queryClient.isFetching()).toBe(0));
  const job = getJob(id);
  if (job) await waitFor(() => expect(job.getState().phase).toBe("done"));
}

const choose = (f: File) => userEvent.upload(screen.getByLabelText(/audio recording/i), f);
const goal = (t = "Walk more in the evenings") => userEvent.type(screen.getByLabelText(/change goal/i), t);

describe("New session form", () => {
  it("has audio, language (auto default, 3 options), optional title and no Advanced section", async () => {
    await open();
    const lang = screen.getByLabelText("Language") as HTMLSelectElement;
    expect(lang.value).toBe("auto");
    expect(Array.from(lang.options).map((o) => o.value)).toEqual(["auto", "en-US", "en-GB"]);
    expect(screen.getByLabelText(/title/i)).toBeInTheDocument();
    expect(screen.queryByText(/advanced/i)).toBeNull();
    expect(screen.getByRole("button", { name: /start/i })).toBeDisabled();
  });

  it("keeps a WebM recording selectable when the advisory limits cannot be loaded", async () => {
    server.use(http.get(`${BASE}/upload-limits`, () => new HttpResponse(null, { status: 503 })));
    await open();
    expect(screen.getByLabelText("Audio recording")).not.toHaveAttribute("accept");
    expect(screen.getByLabelText(/title/i)).not.toHaveAttribute("maxlength");
    await choose(new File(["audio"], "visit.webm", { type: "video/webm" }));
    await goal();
    expect(screen.getByRole("button", { name: "Start" })).toBeEnabled();
  });

  it("blocks audio and transcript on direct entry until coding units become available", async () => {
    server.use(respond.usage(usage({ eval: { month: { used: 20, cap: 20, resets_at: "2027-01-01T00:00:00Z" } } })));
    const { queryClient } = await open();
    expect(await screen.findByText(/reached this month's limit/i)).toHaveTextContent("It resets on Jan 1, 2027 (UTC).");
    expect(screen.getByLabelText("Audio recording")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();
    await userEvent.click(screen.getByRole("radio", { name: "Transcript" }));
    expect(screen.getByLabelText("Transcript file")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();
    expect(track).not.toHaveBeenCalled();

    server.use(respond.usage(usage()));
    await act(() => queryClient.invalidateQueries({ queryKey: ["usage"] }));
    const transcriptInput = screen.getByLabelText("Transcript file");
    await waitFor(() => expect(transcriptInput).toBeEnabled());
    await userEvent.upload(transcriptInput, new File(["Alex: Hello\nSam: Hi"], "visit.txt"));
    await goal();
    await waitFor(() => expect(screen.getByRole("button", { name: "Start" })).toBeEnabled());
  });

  it("allows submission when the usage request is unavailable", async () => {
    server.use(http.get(`${BASE}/usage`, () => new HttpResponse(null, { status: 403 })));
    await open();
    await choose(mp3());
    await goal();
    expect(screen.getByRole("button", { name: "Start" })).toBeEnabled();
  });

  it("blocks an oversized file using the served byte cap", async () => {
    await open();
    const big = new File([new Uint8Array(1)], "big.wav", { type: "audio/wav" });
    Object.defineProperty(big, "size", { value: UPLOAD_LIMITS.max_bytes + 1 });
    await choose(big);
    expect(await screen.findByRole("alert")).toHaveTextContent("over 300 MB");
    expect(screen.getByRole("button", { name: /start/i })).toBeDisabled();
  });

  it("blocks a recording over 20 minutes and warns under 10 from the audio metadata", async () => {
    await open();
    seconds = 26 * 60;
    await choose(mp3());
    await goal();
    expect(await screen.findByRole("alert")).toHaveTextContent("Recordings can be up to 20 minutes long. Upload a shorter recording.");
    expect(screen.getByRole("button", { name: /start/i })).toBeDisabled();
    seconds = 5 * 60;
    await choose(new File([new Uint8Array(100)], "short.mp3", { type: "audio/mpeg" }));
    expect(await screen.findByRole("status")).toHaveTextContent("under 10 minutes");
    expect(screen.getByRole("button", { name: /start/i })).toBeEnabled();
  });

  it("creates the session, requests the audio URL, registers the upload and navigates at once", async () => {
    let finishUpload: () => void = () => {};
    const uploadGate = new Promise<void>((resolve) => { finishUpload = resolve; });
    const transport = audioSuccess(SID, { uploadGate });
    const requests: { method: string; path: string; body: unknown }[] = [];
    server.events.on("request:start", async ({ request }) => {
      const path = new URL(request.url).pathname;
      if (request.method === "POST" && ["/v1/sessions", `/v1/sessions/${SID}/audio`].includes(path)) {
        requests.push({ method: request.method, path, body: await request.clone().json() });
      }
    });
    const { router } = await open();
    await userEvent.type(screen.getByLabelText(/title/i), "Visit 3");
    await userEvent.selectOptions(screen.getByLabelText("Language"), "en-GB");
    await choose(mp3());
    await goal();
    await userEvent.click(screen.getByRole("button", { name: /start/i }));
    await waitFor(() => expect(here(router)).toBe(`/sessions/${SID}`));
    expect(vi.mocked(track).mock.calls).toEqual([
      ["session_create", { kind: "recording", outcome: "success" }],
      ["goal_save", { outcome: "success" }],
    ]);
    const id = here(router).split("/")[2]!;
    const job = getJob(id);
    expect(job).toBeDefined();
    expect(job?.getState().phase).toBe("uploading");
    await waitFor(() => expect(transport.received).toHaveBeenCalledOnce());
    finishUpload();
    await arrived(router);
    await waitFor(() => expect(job?.getState().phase).toBe("done"));
    expect(requests).toEqual([
      { method: "POST", path: "/v1/sessions", body: { title: "Visit 3", language: "en-GB" } },
      { method: "POST", path: `/v1/sessions/${SID}/audio`, body: { content_type: "audio/mpeg", size_bytes: 100, filename_ext: "mp3" } },
    ]);
    expect(transport.received).toHaveBeenCalledExactlyOnceWith({ bytes: Array(100).fill(0), type: "audio/mpeg", signature: "signed-value" });
    expect(transport.complete).toHaveBeenCalledOnce();
    expect(vi.mocked(track).mock.calls).toEqual([
      ["session_create", { kind: "recording", outcome: "success" }],
      ["goal_save", { outcome: "success" }],
      ["upload_transfer", { outcome: "success" }],
      ["upload_complete", { outcome: "success" }],
    ]);
    server.events.removeAllListeners();
  });

  it("shows the refreshed reset date when audio completion loses the last unit", async () => {
    const transport = audioSuccess();
    server.use(http.post(`${BASE}/sessions/${SID}/audio/complete`, () => {
      server.use(respond.usage(usage({ eval: { month: { used: 20, cap: 20, resets_at: "2027-01-01T00:00:00Z" } } })));
      return errorResponse(429, "monthly_cap_reached");
    }, { once: true }));
    const { router } = await open();
    await choose(mp3());
    await goal();
    await userEvent.click(screen.getByRole("button", { name: "Start" }));

    expect(await screen.findByText(/resets on Jan 1, 2027 \(UTC\)/i)).toBeInTheDocument();
    expect(here(router)).toBe(`/sessions/${SID}`);
    const job = getJob(SID);
    expect(job?.getState().phase).toBe("failed");
    expect(vi.mocked(track).mock.calls).toEqual([
      ["session_create", { kind: "recording", outcome: "success" }],
      ["goal_save", { outcome: "success" }],
      ["upload_transfer", { outcome: "success" }],
      ["upload_complete", { outcome: "error", reason: "cap_reached" }],
    ]);

    await userEvent.click(screen.getByRole("button", { name: "Retry upload" }));
    await waitFor(() => expect(job?.getState().phase).toBe("done"));
    expect(transport.received).toHaveBeenCalledOnce();
    expect(transport.complete).toHaveBeenCalledOnce();
    await waitFor(() => expect(vi.mocked(track).mock.calls.slice(4)).toEqual([
      ["upload_retry", { outcome: "success" }],
    ]));
  });

  it("W17: the latest pick wins when an earlier file's check finishes last; Start waits with 'Checking file…'", async () => {
    // jsdom has no media metadata: hold the first file's read, answer the second at once
    let release: () => void = () => {};
    vi.stubGlobal(
      "Audio",
      class {
        onloadedmetadata: (() => void) | null = null;
        onerror: (() => void) | null = null;
        duration = 0;
        preload = "";
        set src(url: string) {
          const slow = url === "blob:slow";
          this.duration = slow ? 60 : 15 * 60;
          if (slow) release = () => this.onloadedmetadata?.();
          else queueMicrotask(() => this.onloadedmetadata?.());
        }
        removeAttribute() {}
      },
    );
    vi.stubGlobal(
      "URL",
      Object.assign(URL, {
        createObjectURL: (f: File) => `blob:${f.name === "slow.mp3" ? "slow" : "fast"}`,
        revokeObjectURL: () => {},
      }),
    );
    await open();
    const start = screen.getByRole("button", { name: /start/i });
    await choose(new File([new Uint8Array(10)], "slow.mp3", { type: "audio/mpeg" }));
    expect(await screen.findByText("Checking file…")).toBeInTheDocument();
    expect(start).toBeDisabled();
    await choose(new File([new Uint8Array(10)], "fast.mp3", { type: "audio/mpeg" }));
    await goal();
    await waitFor(() => expect(start).toBeEnabled());
    act(() => release()); // the old file's answer arrives late
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByRole("status")).toBeNull(); // not slow.mp3's "under 10 minutes"
    expect(screen.queryByText("Checking file…")).toBeNull();
    expect(start).toBeEnabled();
  });

  it("W30: a session prepared after the user left the form does not pull them back", async () => {
    let open_gate: () => void = () => {};
    const gate = new Promise<void>((r) => (open_gate = r));
    acceptSession();
    const transport = audioTransport();
    server.use(
      respond.usage(usage()),
      http.post(`${BASE}/sessions/${SID}/audio`, async () => {
        await gate;
        return HttpResponse.json(transport.target);
      }, { once: true }),
    );
    const { router } = await open();
    await choose(mp3());
    await goal();
    await userEvent.click(screen.getByRole("button", { name: /start/i }));
    await screen.findByRole("button", { name: "Starting…" });
    // The held response proves preparation is in flight before leaving.
    await waitFor(() => expect(screen.getByLabelText(/change goal/i)).toBeDisabled());
    await act(() => router.navigate("/settings"));
    await screen.findByRole("heading", { name: "Settings" });
    open_gate();
    await waitFor(() => expect(transport.complete).toHaveBeenCalledOnce());
    await waitFor(() => expect(getJob(SID)?.active ?? false).toBe(false));
    expect(here(router)).toBe("/settings");
  });

  it("prefills the title from ?from=<id>", async () => {
    const id = "previous-session";
    server.use(respond.sessionDetail(id, sessionDetail({ id, title: "Old visit" })));
    await open(`/sessions/new?from=${id}`);
    await waitFor(() => expect(screen.getByLabelText(/title/i)).toHaveValue("Old visit"));
  });
});

describe("New session form: change goal + one submit (flag off)", () => {
  type Call = { m: string; path: string; body?: unknown };
  let calls: Call[];
  const record = (m: string, path: string, body?: unknown) => calls.push({ m, path, body });
  // Inspect only this submission's requests after its session creation.
  const mine = () => {
    const i = calls.findIndex((c) => c.m === "POST" && c.path === "/v1/sessions");
    return i < 0 ? [] : calls.slice(i);
  };
  const rating = () => mine().filter((c) => c.m === "PUT" && c.path.endsWith("/rating"));
  const audio = () => mine().filter((c) => c.m === "POST" && c.path.endsWith("/audio"));
  const start = () => screen.getByRole("button", { name: /start/i });

  beforeEach(() => {
    calls = [];
    server.events.on("request:start", async ({ request }) => {
      const p = new URL(request.url).pathname;
      if (!p.startsWith("/v1/sessions")) return;
      const text = request.method === "GET" ? "" : await request.clone().text();
      record(request.method, p, text ? JSON.parse(text) : undefined);
    });
  });
  afterEach(() => server.events.removeAllListeners());

  it("has a required Change goal, an optional coded span and no setup-screen fields", async () => {
    await open();
    expect(screen.getByLabelText(/change goal/i)).toBeInTheDocument();
    expect(screen.queryByLabelText(/time range/i)).toBeNull();
    expect(screen.queryByRole("button", { name: /save setup/i })).toBeNull();
    expect(screen.getAllByRole("button", { name: /start|save/i })).toHaveLength(1);
  });


  it("sends a coded span in milliseconds and keeps it out of the rating card", async () => {
    audioSuccess();
    const { router } = await open();
    await choose(mp3());
    await goal();
    await userEvent.type(screen.getByLabelText("Span start (mm:ss)"), "01:30");
    await userEvent.type(screen.getByLabelText("Span end (mm:ss)"), "11:30");
    await userEvent.click(start());
    await arrived(router);
    expect(mine()[0]?.body).toEqual({ language: "auto", coded_span: { start_ms: 90_000, end_ms: 690_000 } });
    expect(JSON.stringify(rating()[0]?.body)).not.toMatch(/span/);
  });

  it("codes the whole session when the span is blank", async () => {
    audioSuccess();
    const { router } = await open();
    await choose(mp3());
    await goal();
    await userEvent.click(start());
    await arrived(router);
    expect(mine()[0]?.body).toEqual({ language: "auto" });
  });

  it("blocks Start with a message for an inverted or over-limit span and makes no request", async () => {
    await open();
    await choose(mp3());
    await goal();
    await userEvent.type(screen.getByLabelText("Span start (mm:ss)"), "10:00");
    await userEvent.type(screen.getByLabelText("Span end (mm:ss)"), "05:00");
    expect(await screen.findByRole("alert")).toHaveTextContent(/end must be after/i);
    expect(start()).toBeDisabled();
    await userEvent.clear(screen.getByLabelText("Span end (mm:ss)"));
    await userEvent.type(screen.getByLabelText("Span end (mm:ss)"), "40:00");
    expect(await screen.findByRole("alert")).toHaveTextContent(/at most 25 minutes/i);
    expect(start()).toBeDisabled();
    expect(calls.filter((c) => c.m === "POST")).toHaveLength(0);
  });

  it("shows the server's invalid_coded_span at the field, not as a card", async () => {
    server.use(http.post(`${BASE}/sessions`, () => errorResponse(422, "invalid_coded_span"), { once: true }));
    await open();
    await choose(mp3());
    await goal();
    await userEvent.type(screen.getByLabelText("Span start (mm:ss)"), "00:00");
    await userEvent.type(screen.getByLabelText("Span end (mm:ss)"), "01:00");
    await userEvent.click(start());
    expect(await screen.findByRole("alert")).toHaveTextContent(/check the coded span/i);
    expect(screen.getByLabelText("Span start (mm:ss)")).toHaveAttribute("aria-invalid", "true");
    expect(track).toHaveBeenCalledExactlyOnceWith("session_create", {
      kind: "recording", outcome: "error", reason: "invalid_input",
    });
  });

  it("keeps the goal field without an unsupported character cap", async () => {
    await open();
    const field = screen.getByLabelText(/change goal/i);
    expect(field.tagName).toBe("TEXTAREA");
    expect(field).not.toHaveAttribute("maxlength");
    expect(screen.queryByText(/0 \/ 1,000/)).not.toBeInTheDocument();
  });

  it("blocks Start while the goal is blank or whitespace, and makes no request", async () => {
    await open();
    await choose(mp3());
    expect(start()).toBeDisabled();
    await goal("   ");
    expect(start()).toBeDisabled();
    expect(calls.filter((c) => c.m === "POST")).toHaveLength(0);
    await userEvent.type(screen.getByLabelText(/change goal/i), "x");
    expect(start()).toBeEnabled();
  });

  it("one click: create session, PUT /rating (final, no_rating, goal only), then audio registration", async () => {
    audioSuccess();
    const keys: string[] = [];
    server.events.on("request:start", ({ request }) => {
      if (request.method === "POST" && new URL(request.url).pathname === "/v1/sessions") keys.push(request.headers.get("idempotency-key") ?? "");
    });
    const { router } = await open();
    await choose(mp3());
    await goal("Walk more");
    await userEvent.dblClick(start());
    await arrived(router);
    expect(keys).toHaveLength(1);
    expect(keys[0]).toMatch(/^[a-f0-9-]{36}$/);
    const order = mine().map((c) => `${c.m} ${c.path.replace(/\/sessions\/[^/]+/, "/sessions/:id")}`);
    expect(order.indexOf("POST /v1/sessions")).toBeLessThan(order.indexOf("PUT /v1/sessions/:id/rating"));
    expect(order.indexOf("PUT /v1/sessions/:id/rating")).toBeLessThan(order.indexOf("POST /v1/sessions/:id/audio"));
    expect(rating()).toHaveLength(1);
    expect(rating()[0]!.body).toEqual({ final: true, no_rating: true, card: { change_goal: "Walk more" } });
    expect(JSON.stringify(rating()[0]!.body)).not.toContain("coded_span");
  });

  it("422 rating_invalid shows a field message and registers no audio", async () => {
    acceptSession();
    server.use(
      http.put(`${BASE}/sessions/${SID}/rating`, () => errorResponse(422, "rating_invalid", { issue: "too_long" }), { once: true }),
    );
    const { router } = await open();
    await choose(mp3());
    await goal("Walk more");
    await userEvent.click(start());
    expect(await screen.findByText("Shorten the change goal and try again.")).toBeInTheDocument();
    expect(audio()).toHaveLength(0);
    expect(here(router)).toBe("/sessions/new");
    expect(vi.mocked(track).mock.calls).toEqual([
      ["session_create", { kind: "recording", outcome: "success" }],
      ["goal_save", { outcome: "error", reason: "invalid_input" }],
    ]);
  });

  it("409 rating_final on the PUT counts as success and audio goes on", async () => {
    audioSuccess();
    server.use(
      http.put(`${BASE}/sessions/${SID}/rating`, () => errorResponse(409, "rating_final"), { once: true }),
    );
    const { router } = await open();
    await choose(mp3());
    await goal();
    await userEvent.click(start());
    await arrived(router);
    expect(audio()).toHaveLength(1);
  });

  it("an audio failure after a good PUT retries without a second PUT", async () => {
    const transport = audioSuccess();
    server.use(http.post(`${BASE}/sessions/${SID}/audio`, () => errorResponse(500, "internal_error"), { once: true }));
    const { router } = await open();
    await choose(mp3());
    await goal();
    await userEvent.click(start());
    await waitFor(() => expect(audio()).toHaveLength(1));
    await waitFor(() => expect(start()).toBeEnabled());
    expect(screen.getByLabelText(/change goal/i)).toBeDisabled(); // saved: an edit would be silently dropped
    await userEvent.click(start());
    await arrived(router);
    expect(audio()).toHaveLength(2);
    expect(transport.complete).toHaveBeenCalledOnce();
    expect(rating()).toHaveLength(1);
    expect(mine().filter((c) => c.m === "POST" && c.path === "/v1/sessions")).toHaveLength(1);
    expect(vi.mocked(track).mock.calls).toEqual([
      ["session_create", { kind: "recording", outcome: "success" }],
      ["goal_save", { outcome: "success" }],
      ["upload_transfer", { outcome: "error", reason: "upstream" }],
      ["upload_transfer", { outcome: "success" }],
      ["upload_complete", { outcome: "success" }],
    ]);
  });
});

describe("Transcript upload", () => {
  async function transcript(file = new File(["Alex: Hello\nSam: Hi"], "visit.txt")) {
    await userEvent.click(screen.getByRole("radio", { name: "Transcript" }));
    await userEvent.setup({ applyAccept: false }).upload(screen.getByLabelText("Transcript file"), file);
  }
  it("uses the served transcript limits in guidance and error copy", async () => {
    server.use(respond.uploadLimits(uploadLimits({ transcript_max_bytes: 2 * 1024 * 1024, transcript_min_words: 75 })));
    await open();
    await transcript(new File(["  "], "visit.txt"));
    expect(screen.getByText(/up to 2 MB/)).toBeInTheDocument();
    await goal();
    await userEvent.click(screen.getByRole("button", { name: "Start" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("at least 75 words");
  });

  it("offers audio or transcript and clears picks when changing source", async () => {
    await open();
    expect(screen.getByRole("radio", { name: "Audio" })).toBeChecked();
    await transcript();
    expect(screen.getByLabelText("Transcript file")).toHaveAttribute("accept", ".json,.txt");
    await goal();
    expect(screen.getByRole("button", { name: "Start" })).toBeEnabled();
    await userEvent.click(screen.getByRole("radio", { name: "Audio" }));
    expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();
  });
  it.each([['visit.pdf', 10, /json or txt/i], ['visit.txt', 1024 * 1024 + 1, /over 1 MB/i]])("blocks %s before submission", async (name, size, message) => {
    await open();
    const f = new File(["x"], name);
    Object.defineProperty(f, "size", { value: size });
    await transcript(f);
    await goal();
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();
  });
  it.each([['visit.txt', 'text/plain', 'Alex: Hello\nSam: Hi'], ['visit.json', 'application/json', '{"turns":[]}']])("PUTs raw %s with auth and no audio steps", async (name, contentType, content) => {
    acceptSession();
    destination(SID, statusDoc({ uid: uidForEmail(USER.email), state: "running", step: "coding", transcript_ready: true, speaker_confirmed: true, rating_submitted: true }));
    const received: unknown[] = [];
    const audio = vi.fn();
    const accepted: Schemas["CreateSessionResponse"] = { session: { id: SID, status: "awaiting_input" } };
    server.events.on("request:start", ({ request }) => { if (request.url.endsWith("/audio") || request.url.endsWith("/audio/complete")) audio(); });
    server.use(http.put(`${BASE}/sessions/${SID}/transcript`, async ({ request }) => {
      received.push({ content: await request.text(), type: request.headers.get("content-type"), authorization: request.headers.get("authorization") });
      return HttpResponse.json(accepted, { status: 202 });
    }, { once: true }));
    const { router, service } = await open();
    const token = await service.getToken();
    await transcript(new File([content], name, { type: "application/octet-stream" }));
    await goal();
    await userEvent.click(screen.getByRole("button", { name: "Start" }));
    await arrived(router);
    expect(token).toBeTruthy();
    expect(received).toEqual([{ content, type: contentType, authorization: `Bearer ${token}` }]);
    expect(audio).not.toHaveBeenCalled();
    server.events.removeAllListeners();
  });
  it.each([
    ['transcript_invalid', /couldn't read this transcript/i], ['transcript_too_large', /over 1 MB/i],
    ['empty_transcript', /at least 50 words/i], ['session_too_long', /25 minutes\..*narrower coded span/i],
  ] as const)("shows the shared error card for %s", async (code, message) => {
    acceptSession();
    const removed = vi.fn();
    server.use(
      http.put(`${BASE}/sessions/${SID}/transcript`, () => errorResponse(422, code, {}, "transcript_ref"), { once: true }),
      http.delete(`${BASE}/sessions/${SID}`, () => { removed(); return new HttpResponse(null, { status: 204 }); }, { once: true }),
    );
    await open();
    await transcript();
    await goal();
    await userEvent.click(screen.getByRole("button", { name: "Start" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    expect(screen.getByRole("alert")).toHaveTextContent("transcript_ref");
    expect(screen.getByRole("alert")).not.toHaveTextContent("private text");
    expect(removed).toHaveBeenCalledOnce();
  });
});

describe("Transcript upload with the mock API", () => {
  it.each([['Alex', 'Sam', true], ['T', 'C', false]])("%s/%s labels use the speaker gate appropriately", async (a, b, gate) => {
    acceptSession();
    transcriptSuccess();
    const doc = statusDoc({ uid: uidForEmail(USER.email), state: gate ? "awaiting_input" : "running", step: gate ? null : "coding", transcript_ready: true, speaker_confirmed: !gate, rating_submitted: true });
    destination(SID, doc);
    if (gate) {
      const speakers: Schemas["SpeakersView"] = { clinician_speaker: null, speakers: [a, b].map((speaker) => ({ speaker, turn_count: 1, samples: ["A synthetic example about walking outside."] })) };
      server.use(http.get(`${BASE}/sessions/${SID}/speakers`, () => HttpResponse.json(speakers)));
    }
    const content = `${a}: ${'A synthetic example about walking outside. '.repeat(5)}\n${b}: ${'Another synthetic example about walking outside. '.repeat(5)}`;
    await open();
    await userEvent.click(screen.getByRole('radio', { name: 'Transcript' }));
    await userEvent.upload(screen.getByLabelText('Transcript file'), new File([content], 'walk.txt', { type: 'text/plain' }));
    await goal();
    await userEvent.click(screen.getByRole('button', { name: 'Start' }));
    await arrived(activeRender!.router);
    await screen.findByRole('list', { name: 'Progress' });
    if (gate) expect(await screen.findByRole('heading', { name: 'Speaker Alex' })).toBeInTheDocument();
    else {
      await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Coding the session'));
      expect(screen.queryByRole('heading', { name: 'Who is the clinician?' })).toBeNull();
    }
  });
});

describe("New session form: prepare failures (M-8, C10, C19)", () => {
  const V1 = "/v1/sessions";
  let calls: { m: string; path: string; body?: unknown }[];
  beforeEach(() => {
    calls = [];
    server.events.on("request:start", async ({ request }) => {
      const p = new URL(request.url).pathname;
      if (!p.startsWith(V1)) return;
      const text = request.method === "GET" ? "" : await request.clone().text();
      let body: unknown;
      try {
        body = text ? JSON.parse(text) : undefined;
      } catch {
        body = text;
      }
      calls.push({ m: request.method, path: p, body });
    });
  });
  afterEach(() => server.events.removeAllListeners());
  const creates = () => calls.filter((c) => c.m === "POST" && c.path === V1);
  const deletes = () => calls.filter((c) => c.m === "DELETE");
  const err422 = (code: Schemas["ErrorDetailModel"]["code"]) => errorResponse(422, code);
  const pickTranscript = async (file: File) => {
    await userEvent.click(screen.getByRole("radio", { name: "Transcript" }));
    await userEvent.setup({ applyAccept: false }).upload(screen.getByLabelText("Transcript file"), file);
    await goal();
  };
  const startBtn = () => screen.getByRole("button", { name: "Start" });

  it("M-8: a transcript that is not valid JSON is rejected before any session is created", async () => {
    await open();
    await pickTranscript(new File(["{not json"], "visit.json"));
    await userEvent.click(startBtn());
    expect(await screen.findByRole("alert")).toHaveTextContent(/couldn't read this transcript/i);
    expect(creates()).toHaveLength(0);
    expect(track).toHaveBeenCalledExactlyOnceWith("transcript_submit", { outcome: "error", reason: "invalid_file" });
  });

  it("M-8: an empty transcript is rejected before any session is created", async () => {
    await open();
    await pickTranscript(new File(["   \n"], "visit.txt"));
    await userEvent.click(startBtn());
    expect(await screen.findByRole("alert")).toHaveTextContent(/at least 50 words/i);
    expect(creates()).toHaveLength(0);
  });

  it("M-8: a terminal transcript error deletes the just-created session, and a resubmit starts clean", async () => {
    acceptSession();
    deleteSession();
    server.use(http.put(`${BASE}/sessions/${SID}/transcript`, () => err422("transcript_invalid"), { once: true }));
    const { router } = await open();
    await pickTranscript(new File(["Alex: Hello\nSam: Hi"], "visit.txt"));
    await userEvent.click(startBtn());
    expect(await screen.findByRole("alert")).toHaveTextContent(/couldn't read this transcript/i);
    await waitFor(() => expect(deletes()).toHaveLength(1));
    const orphan = creates().length === 1 ? deletes()[0]!.path.split("/")[3] : "";
    expect(orphan).toBeTruthy();
    expect(startBtn()).toBeEnabled();
    expect(screen.getByLabelText(/change goal/i)).toBeEnabled(); // nothing is locked to the deleted session
    const next = "fresh-upload-session";
    acceptSession(next);
    transcriptSuccess(next);
    await userEvent.type(screen.getByLabelText(/title/i), "Fixed");
    await userEvent.click(startBtn());
    await arrived(router, next);
    expect(creates()).toHaveLength(2);
    expect(here(router)).not.toContain(orphan!);
    expect(vi.mocked(track).mock.calls).toEqual([
      ["session_create", { kind: "transcript", outcome: "success" }],
      ["goal_save", { outcome: "success" }],
      ["transcript_submit", { outcome: "error", reason: "invalid_file" }],
      ["session_create", { kind: "transcript", outcome: "success" }],
      ["goal_save", { outcome: "success" }],
      ["transcript_submit", { outcome: "success" }],
    ]);
  });

  it("keeps the session when transcript submit hits the cap and shows the refreshed reset date", async () => {
    acceptSession();
    server.use(http.put(`${BASE}/sessions/${SID}/transcript`, () => {
      server.use(respond.usage(usage({ eval: { month: { used: 20, cap: 20, resets_at: "2027-01-01T00:00:00Z" } } })));
      return errorResponse(429, "monthly_cap_reached");
    }, { once: true }));
    const { router, queryClient } = await open();
    await pickTranscript(new File(["Alex: Hello\nSam: Hi"], "visit.txt"));
    await userEvent.click(startBtn());

    expect(await screen.findByText(/resets on Jan 1, 2027 \(UTC\)/i)).toBeInTheDocument();
    expect(here(router)).toBe("/sessions/new");
    expect(startBtn()).toBeDisabled();
    expect(deletes()).toHaveLength(0);
    expect(vi.mocked(track).mock.calls).toEqual([
      ["session_create", { kind: "transcript", outcome: "success" }],
      ["goal_save", { outcome: "success" }],
      ["transcript_submit", { outcome: "error", reason: "cap_reached" }],
    ]);

    server.use(respond.usage(usage()));
    transcriptSuccess();
    await act(() => queryClient.invalidateQueries({ queryKey: ["usage"] }));
    await waitFor(() => expect(startBtn()).toBeEnabled());
    await userEvent.click(startBtn());
    await arrived(router);
    expect(creates()).toHaveLength(1);
    expect(calls.filter((c) => c.m === "PUT" && c.path.endsWith("/rating"))).toHaveLength(1);
    expect(vi.mocked(track).mock.calls.slice(3)).toEqual([
      ["transcript_submit", { outcome: "success" }],
    ]);
  });

  it("M-8: resubmitting the same body after cleanup creates a fresh session (new idempotency key)", async () => {
    acceptSession();
    deleteSession();
    server.use(http.put(`${BASE}/sessions/${SID}/transcript`, () => err422("transcript_invalid"), { once: true }));
    const keys: string[] = [];
    server.events.on("request:start", ({ request }) => {
      const k = request.headers.get("idempotency-key");
      if (k && request.method === "POST") keys.push(k);
    });
    await open();
    await pickTranscript(new File(["Alex: Hello\nSam: Hi"], "visit.txt"));
    await userEvent.click(startBtn());
    await waitFor(() => expect(deletes()).toHaveLength(1));
    await waitFor(() => expect(startBtn()).toBeEnabled());
    const next = "second-invalid-session";
    acceptSession(next);
    deleteSession(next);
    server.use(http.put(`${BASE}/sessions/${next}/transcript`, () => err422("transcript_invalid"), { once: true }));
    await userEvent.click(startBtn());
    await waitFor(() => expect(deletes()).toHaveLength(2));
    expect(keys).toHaveLength(2);
    expect(new Set(keys).size).toBe(2);
    await waitFor(() => expect(startBtn()).toBeEnabled());
  });

  it("M-8: a terminal audio prepare error (422) deletes the new session", async () => {
    acceptSession();
    deleteSession();
    server.use(http.post(`${BASE}/sessions/${SID}/audio`, () => err422("unsupported_audio"), { once: true }));
    await open();
    await choose(mp3());
    await goal();
    await userEvent.click(startBtn());
    expect(await screen.findByRole("alert")).toHaveTextContent(/can't use this file type/i);
    await waitFor(() => expect(deletes()).toHaveLength(1));
  });

  it("C10: the chosen language is sent with the session create on the transcript path", async () => {
    acceptSession();
    transcriptSuccess();
    const { router } = await open();
    await userEvent.selectOptions(screen.getByLabelText("Language"), "en-GB");
    await pickTranscript(new File(["Alex: Hello\nSam: Hi"], "visit.txt"));
    await userEvent.click(startBtn());
    await arrived(router);
    expect(creates()[0]!.body).toMatchObject({ language: "en-GB" });
  });

  it("C19: the audio note is derived from the served upload limits", async () => {
    server.use(
      respond.uploadLimits(uploadLimits({ ...UPLOAD_LIMITS, max_bytes: 100 * 1024 * 1024, max_duration_s: 30 * 60, short_warning_s: 8 * 60,
        extensions: ["ogg"], mime_types: ["audio/ogg"], session_title_max_chars: 42 })),
    );
    await open();
    expect(await screen.findByText(/up to 100 MB, 8 to 30 minutes/)).toBeInTheDocument();
    expect(screen.queryByText(/300 MB/)).toBeNull();
    expect(screen.getByLabelText("Audio recording")).toHaveAttribute("accept", ".ogg,audio/ogg");
    expect(screen.getByLabelText(/title/i)).toHaveAttribute("maxlength", "42");
  });
});
