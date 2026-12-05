import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { track } from "@/app/analytics";
import { getStatusListener, setStatusListener, type SessionStatusDoc } from "@/api/statusListener";
import { apiBaseUrl } from "@/api/client";
import type { components } from "@/api/schema";
import { drinkingSampleReport, drinkingSampleTurns } from "@/features/report/sample";
import { respond, reportView, sessionDetail, uploadLimits, usage } from "tests/helpers/api";
import { server } from "tests/helpers/server";
import { createMemoryStatusEmitter, statusDoc, statusSource } from "tests/helpers/statusSource";
import { getJob } from "@/features/upload/uploader";
import { here, renderApp, uidForEmail } from "tests/helpers/renderApp";

vi.mock(import("@/app/analytics"), async (load) => ({ ...await load(), track: vi.fn() }));
beforeEach(() => vi.mocked(track).mockClear());

const EMAIL = "rater@clinic.org";
const UID = uidForEmail("rater@clinic.org");
const USER = { email: EMAIL, verified: true };

type Schemas = components["schemas"];
const SID = "session-page";
const endpoint = (path = "") => `${apiBaseUrl()}/sessions/${SID}${path}`;
const now = () => new Date().toISOString();
const snapshot = (patch: Partial<SessionStatusDoc> = {}) => statusDoc({ uid: UID, updated_at: now(), ...patch });
const awaiting = (patch: Partial<SessionStatusDoc> = {}) => snapshot({ state: "awaiting_input", progress: 40, transcript_ready: true, ...patch });
const finalRating = (goal: string): Schemas["RatingView"] => ({
  final: { card: { change_goal: goal }, no_rating: true, rating_id: "rating1" },
});
const speakerView: Schemas["SpeakersView"] = {
  clinician_speaker: null,
  speakers: [
    { speaker: "spk_0", turn_count: 1, samples: ["Let's talk about walking."] },
    { speaker: "spk_1", turn_count: 1, samples: ["I want to walk more."] },
  ],
};
/** Register literal read responses; status changes are always supplied by each case. */
const session = (options: {
  doc?: SessionStatusDoc;
  detail?: Partial<Schemas["SessionDetail"]>;
  rating?: Schemas["RatingView"];
  speakers?: Schemas["SpeakersView"];
} = {}) => {
  const doc = options.doc ?? snapshot();
  const detail = sessionDetail({ id: SID, status: doc.state === "upload_failed" ? "failed" : doc.state,
    flags: { transcript_ready: doc.transcript_ready, speaker_confirmed: doc.speaker_confirmed,
      rating_submitted: doc.rating_submitted, has_rating: false }, ...options.detail });
  server.use(
    respond.sessionDetail(SID, detail),
    http.get(endpoint("/rating"), () => HttpResponse.json(options.rating ?? {} satisfies Schemas["RatingView"])),
    respond.uploadLimits(uploadLimits({ max_duration_s: 1200 })),
  );
  if (options.speakers) server.use(http.get(endpoint("/speakers"), () => HttpResponse.json(options.speakers)));
  statusSource.emit(SID, doc);
  return SID;
};
const report = () => server.use(
  respond.reportView(SID, 1, reportView({ report: drinkingSampleReport as unknown as Record<string, unknown> })),
  http.get(endpoint("/transcript"), () => HttpResponse.json({ turns: drinkingSampleTurns } satisfies Schemas["TranscriptView"])),
);
let rendered: Awaited<ReturnType<typeof renderApp>> | undefined;
let pending: Promise<unknown>[] = [];
const open = async (sid: string) => {
  rendered = await renderApp(`/sessions/${sid}`, { user: USER });
  await waitFor(() => expect(rendered!.queryClient.isFetching()).toBe(0));
  // SetupFallback reads imperatively rather than through the query client.
  await Promise.all(pending);
  return rendered;
};
const emit = (doc: SessionStatusDoc) => act(() => statusSource.emit(SID, doc));
const missing = (id: string, status = 404, code: Schemas["ErrorResponse"]["details"][number]["code"] = "not_found") => {
  setStatusListener(createMemoryStatusEmitter({ reportMissing: true }));
  server.use(http.get(`${apiBaseUrl()}/sessions/${id}`, () => HttpResponse.json({
    schema_version: "0.0.1", status, message: "x", details: [{ code, message: "x" }], request_id: "req_lookup",
  } satisfies Schemas["ErrorResponse"], { status })));
};
const cancelResponse = (counted: boolean) => server.use(http.post(endpoint("/cancel"), async ({ request }) => {
  expect(await request.text()).toBe("");
  return HttpResponse.json({ counted } satisfies Schemas["CancelResult"]);
}));
const deleteResponse = () => {
  const requests: string[] = [];
  server.use(
    http.delete(endpoint(), async ({ request }) => {
      requests.push(request.method);
      expect(await request.text()).toBe("");
      return new HttpResponse(null, { status: 204 });
    }),
    http.get(`${apiBaseUrl()}/sessions`, () => HttpResponse.json({ items: [] } satisfies Schemas["SessionList"])),
  );
  return requests;
};
/** Waits for the first snapshot (the timeline), then returns the live status region. */
const ready = async () => {
  await screen.findByRole("list", { name: "Progress" });
  return screen.getByRole("status");
};
const progress = () => screen.getByRole("list", { name: "Progress" });
const stepItem = (label: string) =>
  within(progress())
    .getAllByRole("listitem")
    .find((li) => li.textContent?.replace(/^✓/, "").startsWith(label))!;

let getCalls: string[] = [];
beforeEach(() => {
  getCalls = [];
  pending = [];
  rendered = undefined;
  const realFetch = globalThis.fetch;
  vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
    const result = realFetch(input, init);
    pending.push(result);
    return result;
  });
  server.events.on("request:start", ({ request }) => {
    const u = new URL(request.url);
    if (request.method === "GET" && /\/v1\/sessions\/[^/]+$/.test(u.pathname)) getCalls.push(u.pathname);
  });
});
afterEach(async () => {
  cleanup();
  try {
    await Promise.all(pending);
  } finally {
    server.events.removeAllListeners();
    vi.restoreAllMocks();
  }
});

const failedDoc = (sid: string, code: string): SessionStatusDoc => ({
  uid: UID,
  state: "failed",
  step: null,
  progress: 40,
  error_code: code,
  latest_report_version: null,
  error_kind: null,
  retries_left: null,
  counted: null,
  started_at: null,
  stage_started_at: null,
  waited_ms: 0,
  audio_s: null,
  progress_next: null,
  stage_expected_s: null,
  updated_at: new Date().toISOString(),
  transcript_ready: true,
  speaker_confirmed: true,
  rating_submitted: true,
});

describe("session page: navigation and heading", () => {
  it("uses the session name in the heading", async () => {
    const sid = session({ detail: { title: "Walking practice" } });
    await open(sid);
    expect(await screen.findByRole("heading", { level: 1, name: "Session - Walking practice" })).toBeInTheDocument();
  });

  it("falls back to the first 20 characters of the saved change goal", async () => {
    const sid = session({ rating: finalRating("Walk outside every afternoon") });
    await open(sid);
    expect(await screen.findByRole("heading", { level: 1, name: "Session - Walk outside every a…" })).toBeInTheDocument();
  });

  it("opens an existing completed session directly as its report", async () => {
    const sid = session({ doc: awaiting({ state: "report_ready", speaker_confirmed: true, rating_submitted: true, latest_report_version: 1 }),
      detail: { latest_report_version: 1 }, rating: finalRating("g") });
    report();
    const { router } = await open(sid);
    await waitFor(() => expect(here(router)).toBe(`/sessions/${sid}/reports/1`));
    expect(router.state.historyAction).toBe("REPLACE");
  });

  it("uses the completed detail response when the status listener has not answered", async () => {
    const sid = session({ doc: awaiting({ state: "report_ready", speaker_confirmed: true, rating_submitted: true, latest_report_version: 1 }),
      detail: { latest_report_version: 1 }, rating: finalRating("g") });
    report();
    setStatusListener({ subscribe: () => () => {} });
    const { router } = await open(sid);
    await waitFor(() => expect(here(router)).toBe(`/sessions/${sid}/reports/1`));
  });

  it("keeps whole Unicode characters in the change-goal heading", async () => {
    const sid = session({ rating: finalRating(`${"🙂".repeat(19)}🧠hello`) });
    await open(sid);
    expect(await screen.findByRole("heading", { level: 1, name: `Session - ${"🙂".repeat(19)}🧠…` })).toBeInTheDocument();
  });

  it("keeps cancel below the steps and does not offer deletion before a report", async () => {
    const sid = session();
    await open(sid);
    await ready();
    const cancel = screen.getByRole("button", { name: "Cancel session" });
    expect(progress().compareDocumentPosition(cancel) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Delete session" })).not.toBeInTheDocument();
  });
});

describe("session page: status listener", () => {
  it("attaches to the status doc and follows it while loading session metadata", async () => {
    const sid = session();
    await open(sid);
    expect(await screen.findByRole("heading", { level: 1, name: "Session" })).toBeInTheDocument();
    expect(await ready()).toHaveTextContent("Getting ready to upload your recording.");
    emit(snapshot({ state: "uploading", progress: 5 }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Uploading your recording."));
    emit(snapshot({ state: "validating", progress: 10 }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Checking your audio."));
    emit(snapshot({ state: "transcribing", progress: 20 }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Transcribing the recording."));
    expect(stepItem("Transcribe")).toHaveTextContent(/in progress/i);
    expect(screen.getByRole("status")).toHaveAttribute("aria-live", "polite");
    expect(getCalls).toContain(`/v1/sessions/${sid}`);
  });

  it("names what is missing in awaiting_input: both, then each one", async () => {
    const sid = session({ doc: awaiting(), speakers: speakerView });
    await open(sid);
    const status = await ready();
    await waitFor(() => {
      expect(status).toHaveTextContent("Confirm who the clinician is");
      expect(status).toHaveTextContent("Waiting for your change goal");
    });
    emit(awaiting({ speaker_confirmed: true }));
    await waitFor(() => expect(status).not.toHaveTextContent("Confirm who the clinician is"));
    expect(status).toHaveTextContent("Waiting for your change goal");
  });

  it("shows run sub-labels and elapsed time, then links the report", async () => {
    const sid = session({ doc: awaiting({ speaker_confirmed: true }) });
    await open(sid);
    await ready();
    emit(awaiting({ state: "running", step: "code", speaker_confirmed: true, rating_submitted: true }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Coding the session"));
    expect(screen.getByText(/Elapsed \d+:\d\d/)).toBeInTheDocument();
    emit(awaiting({ state: "running", step: "tips", speaker_confirmed: true, rating_submitted: true }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Writing tips"));
    report();
    emit(awaiting({ state: "report_ready", speaker_confirmed: true, rating_submitted: true, latest_report_version: 1 }));
    await screen.findByRole("heading", { level: 1, name: "Report" });
    // flag off: no card, no fallback (submitted); no submit buttons, no Run again
    expect(screen.queryByRole("textbox", { name: "Change goal" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /submit rating|no rating/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /run again/i })).not.toBeInTheDocument();
    expect(screen.queryByText(/Your rating is final/)).not.toBeInTheDocument();
  });

  it("does not poll GET /sessions/{id} while a session runs", async () => {
    const sid = session({ doc: awaiting({ state: "running", step: "code", speaker_confirmed: true, rating_submitted: true }), rating: finalRating("g") });
    await open(sid);
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Coding the session"));
    vi.useFakeTimers();
    try {
      for (const step of ["code", "tips", "tips"]) {
        await act(async () => {
          statusSource.emit(sid, awaiting({ state: "running", step, speaker_confirmed: true, rating_submitted: true }));
          await vi.advanceTimersByTimeAsync(1000);
        });
        expect(screen.getByRole("status")).toHaveTextContent(step === "code" ? "Coding the session" : "Writing tips");
      }
      expect(getCalls).toEqual([`/v1/sessions/${sid}`]);
    } finally {
      vi.useRealTimers();
    }
  });

  it("on a listener error polls the detail and resubscribes; no stopped notice until retries run out", async () => {
    const sid = session({ doc: awaiting(), speakers: speakerView });
    await open(sid);
    await ready();
    act(() => statusSource.emitError(sid, new Error("permission-denied")));
    await waitFor(() => expect(getCalls).toHaveLength(1));
    expect(screen.getByRole("status")).toHaveTextContent("Confirm who the clinician is");
    expect(screen.queryByText(/live updates stopped/i)).not.toBeInTheDocument();
    // the listener resubscribes (1 s backoff) and live updates resume
    emit(awaiting({ speaker_confirmed: true }));
    await waitFor(() => expect(screen.getByRole("status")).not.toHaveTextContent("Confirm who the clinician is"), { timeout: 3000 });
  });

  it("shows a friendly not-found card when the fallback GET is a 404", async () => {
    // The heading shows on DOM commit, before the passive effect attaches the listener. Emitting
    // earlier is silently dropped (no fallback GET, no alert), so wait for the subscription itself.
    let subscribed = 0;
    server.use(http.get(`${apiBaseUrl()}/sessions/s_nope`, () => HttpResponse.json({
      schema_version: "0.0.1", status: 404, message: "x", request_id: "req_lookup", details: [{ code: "not_found", message: "x" }],
    } satisfies Schemas["ErrorResponse"], { status: 404 })));
    const inner = getStatusListener();
    setStatusListener({
      subscribe(id, a, b) {
        subscribed++;
        return inner.subscribe(id, a, b);
      },
    });
    await open("s_nope");
    await screen.findByRole("heading", { level: 1, name: "Session" });
    await waitFor(() => expect(subscribed).toBeGreaterThanOrEqual(1));
    act(() => statusSource.emitError("s_nope", new Error("permission-denied")));
    const card = await screen.findByRole("alert");
    expect(card).toHaveTextContent(/we couldn't find this session/i);
    expect(card).not.toHaveTextContent(/upload/i);
    expect(screen.getByRole("link", { name: /back to your sessions/i })).toHaveAttribute("href", "/sessions");
  });

  it("an unknown session id ends in the not-found card, not an endless spinner", async () => {
    missing("s_nope");
    await open("s_nope");
    const card = await screen.findByRole("alert", undefined, { timeout: 4000 });
    expect(card).toHaveTextContent(/we couldn't find this session/i);
    expect(card).not.toHaveTextContent(/upload/i);
  });

  it("a malformed session id (422 invalid_parameters) shows the same not-found card", async () => {
    missing("not-hex", 422, "invalid_parameters");
    await open("not-hex");
    const card = await screen.findByRole("alert", undefined, { timeout: 4000 });
    expect(card).toHaveTextContent(/we couldn't find this session/i);
    expect(card).not.toHaveTextContent(/upload/i);
  });

  it("unsubscribes when the user leaves the page", async () => {
    const sid = session();
    const inner = getStatusListener();
    let active = 0;
    setStatusListener({
      subscribe(id, a, b) {
        active++;
        const off = inner.subscribe(id, a, b);
        return () => {
          active--;
          off();
        };
      },
    });
    const { router } = await open(sid);
    await ready();
    expect(active).toBe(1);
    server.use(respond.usage(usage()));
    await act(() => router.navigate("/settings"));
    await screen.findByRole("heading", { level: 1, name: "Settings" });
    await waitFor(() => expect(rendered!.queryClient.isFetching()).toBe(0));
    expect(active).toBe(0);
  });
});

describe("session page: slots", () => {
  it("renders the upload slot while uploading and the speaker gate when needed, no rating card", async () => {
    const sid = session();
    await open(sid);
    await ready();
    expect(document.querySelector('[data-slot="upload"]')).not.toBeNull();
    expect(document.querySelector('[data-slot="speaker-gate"]')).toBeNull();
    server.use(http.get(endpoint("/speakers"), () => HttpResponse.json(speakerView)));
    emit(awaiting());
    await waitFor(() => expect(document.querySelector('[data-slot="speaker-gate"]')).not.toBeNull());
    expect(document.querySelector('[data-slot="upload"]')).toBeNull();
    emit(awaiting({ speaker_confirmed: true }));
    await waitFor(() => expect(document.querySelector('[data-slot="speaker-gate"]')).toBeNull());
  });
});

describe("session page: change goal recovery", () => {
  it("renders no rating card or score fields", async () => {
    const sid = session();
    await open(sid);
    await ready();
    expect(document.querySelector('[data-slot="rating-card"]')).toBeNull();
    expect(document.querySelector('[id^="rating-globals-"]')).toBeNull();
    expect(screen.queryByRole("button", { name: /submit rating|no rating/i })).not.toBeInTheDocument();
  });

  it("shows the Continue fallback for an unsubmitted session, prefilled from the draft, PUT only", async () => {
    const sid = session({ rating: { draft: { card: { change_goal: "Draft goal" }, updated_at: now() } } });
    const puts: unknown[] = [];
    server.use(http.put(endpoint("/rating"), async ({ request }) => {
      puts.push(await request.json());
      return HttpResponse.json({ final: true, no_rating: true, has_rating: false, updated_at: now() } satisfies Schemas["RatingSaved"]);
    }));
    await open(sid);
    const field = await screen.findByLabelText("Change goal");
    await waitFor(() => expect(field).toHaveValue("Draft goal"));
    expect(document.querySelector('[data-slot="rating-fallback"]')).not.toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    await waitFor(() => expect(puts).toEqual([{ final: true, no_rating: true, card: { change_goal: "Draft goal" } }]));
    await waitFor(() => expect(track).toHaveBeenCalledExactlyOnceWith("goal_save", { outcome: "success" }));
    emit(snapshot({ rating_submitted: true }));
    await waitFor(() => expect(screen.queryByLabelText("Change goal")).not.toBeInTheDocument());
  });

  it("shows the fallback with an empty field when there is no draft, and blocks a blank goal", async () => {
    const mutations: string[] = [];
    server.events.on("request:start", ({ request }) => { if (request.method === "PUT") mutations.push(request.url); });
    const sid = session();
    await open(sid);
    const field = await screen.findByLabelText("Change goal");
    expect(field).toHaveValue("");
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/required/i);
    expect(mutations).toEqual([]);
    expect(vi.mocked(track).mock.calls.filter(([name]) => name === "goal_save")).toEqual([]);
  });

  it("tracks a rejected change goal save with its reason", async () => {
    const sid = session({ rating: { draft: { card: { change_goal: "Draft goal" }, updated_at: now() } } });
    server.use(http.put(endpoint("/rating"), () => HttpResponse.json(
      { schema_version: "0.0.1", status: 422, message: "x", details: [{ code: "rating_invalid", message: "x" }], request_id: "req_1" } satisfies Schemas["ErrorResponse"],
      { status: 422 },
    )));
    await open(sid);
    const field = await screen.findByLabelText("Change goal");
    await waitFor(() => expect(field).toHaveValue("Draft goal"));
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    await waitFor(() => expect(track).toHaveBeenCalledExactlyOnceWith("goal_save", { outcome: "error", reason: "invalid_input" }));
  });

  it("reports a draft read failure and keeps the change goal field available", async () => {
    const sid = session();
    server.use(http.get(endpoint("/rating"), () => new HttpResponse(null, { status: 503 })));
    await open(sid);
    expect(await screen.findByRole("alert")).toHaveTextContent("We couldn't load the saved change goal.");
    expect(screen.getByLabelText("Change goal")).toBeEnabled();
  });

  it("does not show the fallback once submitted", async () => {
    const sid = session({ doc: awaiting({ rating_submitted: true }), rating: finalRating("g"), speakers: speakerView });
    await open(sid);
    await ready();
    expect(document.querySelector('[data-slot="rating-fallback"]')).toBeNull();
    expect(screen.queryByLabelText("Change goal")).not.toBeInTheDocument();
  });
});

describe("session page: upload incomplete", () => {
  const incompleteDoc = (): SessionStatusDoc => ({
    ...failedDoc("x", "x"),
    state: "upload_incomplete",
    error_code: null,
    transcript_ready: false,
    speaker_confirmed: false,
    rating_submitted: false,
    progress: 5,
  });

  afterEach(() => vi.unstubAllGlobals());

  it("offers Resume upload (pick the file again) and Delete; resuming registers a new upload", async () => {
    vi.stubGlobal(
      "Audio",
      class {
        duration = 15 * 60;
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
    const sid = session();
    const registrations: unknown[] = [];
    const uploads: string[] = [];
    const completions: string[] = [];
    const target = `${window.location.origin}/session-audio`;
    server.use(
      http.post(endpoint("/audio"), async ({ request }) => {
        registrations.push(await request.json());
        return HttpResponse.json({ upload_id: "upload1", upload_url: target, required_headers: { "Content-Type": "audio/mpeg" } } satisfies Schemas["AudioUploadResponse"]);
      }),
      http.put(target, async ({ request }) => {
        uploads.push(request.headers.get("content-type") ?? "");
        expect((await request.arrayBuffer()).byteLength).toBe(10);
        return new HttpResponse(null, { status: 200 });
      }),
      http.post(endpoint("/audio/complete"), async ({ request }) => {
        completions.push(await request.text());
        return HttpResponse.json({ session: { id: sid, status: "validating" } } satisfies Record<string, Schemas["SessionRef"]>, { status: 202 });
      }),
    );
    await open(sid);
    await ready();
    act(() => statusSource.emit(sid, incompleteDoc()));
    expect(await screen.findByText(/upload didn't finish/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Delete session" })).not.toBeInTheDocument();
    const resume = screen.getByRole("button", { name: "Resume upload" });
    expect(resume).toBeDisabled();
    await userEvent.upload(
      screen.getByLabelText(/audio recording/i),
      new File([new Uint8Array(10)], "visit.mp3", { type: "audio/mpeg" }),
    );
    await waitFor(() => expect(resume).toBeEnabled());
    await userEvent.click(resume);
    await waitFor(() => expect(getJob(sid)).toBeDefined());
    await waitFor(() => expect(getJob(sid)?.getState().phase).toBe("done"));
    expect(registrations).toEqual([{ content_type: "audio/mpeg", size_bytes: 10, filename_ext: "mp3" }]);
    expect(uploads).toEqual(["audio/mpeg"]);
    expect(completions).toEqual([""]);
    emit(snapshot({ state: "validating", progress: 10 }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Checking your audio."));
  });
});

describe("session page: failure cards", () => {
  const withKind = (sid: string, code: string, extra: Partial<SessionStatusDoc>): SessionStatusDoc =>
    ({ ...failedDoc(sid, code), ...extra });
  const show = async (extra: Partial<SessionStatusDoc>, code = "upstream_unavailable") => {
    const sid = session();
    await open(sid);
    await ready();
    act(() => statusSource.emit(sid, withKind(sid, code, extra)));
    return { sid, card: await screen.findByRole("alert") };
  };

  it("a failed session offers Delete (every kind), which confirms and returns to the list", async () => {
    const sid = session();
    const { router } = await open(sid);
    await ready();
    act(() => statusSource.emit(sid, withKind(sid, "upstream_unavailable", { error_kind: "transient", retries_left: 2 })));
    await screen.findByRole("alert");
    const deletes = deleteResponse();
    await userEvent.click(screen.getByRole("button", { name: "Delete session" }));
    await userEvent.click(screen.getByRole("button", { name: "Delete permanently" }));
    await waitFor(() => expect(here(router)).toBe("/sessions"));
    expect(deletes).toEqual(["DELETE"]);
    expect(vi.mocked(track).mock.calls.filter(([name]) => name === "session_delete")).toEqual([
      ["session_delete", { outcome: "success" }],
    ]);
  });

  it("a permanently failed session also offers Delete", async () => {
    const { card } = await show({ error_kind: "permanent_internal" }, "internal");
    expect(card).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Delete session" })).toBeInTheDocument();
  });

  it("the in-progress steps view never offers Delete", async () => {
    const sid = session({ doc: awaiting(), speakers: speakerView });
    await open(sid);
    await ready();
    for (const state of ["created", "validating", "transcribing", "awaiting_input", "running"] as const) {
      act(() => statusSource.emit(sid, { ...failedDoc(sid, "x"), state, error_code: null }));
      await screen.findByRole("list", { name: "Progress" });
      expect(screen.queryByRole("button", { name: "Delete session" })).not.toBeInTheDocument();
    }
  });

  it("transient with retries left: message, not-counted sentence, Reference, disabled Retry (5)", async () => {
    const { sid, card } = await show({ error_kind: "transient", retries_left: 2, counted: false });
    expect(card).toHaveTextContent(/busy right now/i);
    expect(card).toHaveTextContent("This did not count toward your limit.");
    expect(card).toHaveTextContent(`Reference: ${sid}`);
    expect(within(card).getByRole("button", { name: "Retry (5)" })).toHaveAttribute("aria-disabled", "true");
    expect(within(card).queryByRole("link", { name: /Start a new session|Upload a different file/ })).not.toBeInTheDocument();
  });

  it("Retry enables after 5 s and POSTs /sessions/{id}/retry", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      let posts = 0;
      server.use(
        http.post(endpoint("/retry"), async ({ request }) => {
          expect(await request.text()).toBe("");
          posts += 1;
          return HttpResponse.json({ session: { id: SID, status: "running" } } satisfies Schemas["RetryStarted"], { status: 202 });
        }),
      );
      const { card } = await show({ error_kind: "transient", retries_left: 1 });
      await act(async () => void vi.advanceTimersByTime(5000));
      const btn = within(card).getByRole("button", { name: "Retry" });
      await act(async () => btn.click());
      await waitFor(() => expect(posts).toBe(1));
      await waitFor(() => expect(track).toHaveBeenCalledExactlyOnceWith("coding_retry", { outcome: "success" }));
    } finally {
      vi.useRealTimers();
    }
  });

  it("Retry unlocks again when a failed->failed snapshot changes retries_left after a successful retry", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      let posts = 0;
      server.use(
        http.post(endpoint("/retry"), async ({ request }) => {
          expect(await request.text()).toBe("");
          posts += 1;
          return HttpResponse.json({ session: { id: SID, status: "running" } } satisfies Schemas["RetryStarted"], { status: 202 });
        }),
      );
      const { sid, card } = await show({ error_kind: "transient", retries_left: 2 });
      await act(async () => void vi.advanceTimersByTime(5000));
      await act(async () => within(card).getByRole("button", { name: "Retry" }).click());
      await waitFor(() => expect(posts).toBe(1));
      // locked while the successful POST waits for the status doc to move
      await waitFor(() => expect(within(card).getByRole("button", { name: /Retry/ })).toHaveAttribute("aria-disabled", "true"));
      act(() => statusSource.emit(sid, withKind(sid, "upstream_unavailable", { error_kind: "transient", retries_left: 1 })));
      await act(async () => void vi.advanceTimersByTime(5000));
      await waitFor(() =>
        expect(within(screen.getByRole("alert")).getByRole("button", { name: "Retry" })).not.toHaveAttribute("aria-disabled", "true"),
      );
    } finally {
      vi.useRealTimers();
    }
  });

  it("transient at retries_left=0: several-tries copy and a new-session CTA, no Retry", async () => {
    const { sid, card } = await show({ error_kind: "transient", retries_left: 0 });
    expect(card).toHaveTextContent("We couldn't finish this after several tries. Start a new session.");
    expect(card).toHaveTextContent(`Reference: ${sid}`);
    expect(within(card).getByRole("link", { name: "Start a new session" })).toHaveAttribute("href", "/sessions/new");
    expect(within(card).queryByRole("button", { name: /Retry/ })).not.toBeInTheDocument();
  });

  it("permanent_internal: our-side copy, new-session CTA, no Retry", async () => {
    const { sid, card } = await show({ error_kind: "permanent_internal", retries_left: 0 }, "internal_error");
    expect(card).toHaveTextContent(
      "Something went wrong on our side. This did not count toward your limit. Please start a new session.",
    );
    expect(card).toHaveTextContent(`Reference: ${sid}`);
    expect(within(card).getByRole("link", { name: "Start a new session" })).toBeInTheDocument();
    expect(within(card).queryByRole("button", { name: /Retry/ })).not.toBeInTheDocument();
  });

  it.each([
    ["unsupported_audio", /can't use this file type/i],
    ["audio_unreadable", /couldn't read this audio file/i],
    ["no_speech", /couldn't hear enough speech in this recording/i],
    ["speakers_not_separated", /couldn't tell the two speakers apart in this recording/i],
    ["transcription_failed", /Transcription didn't finish/i],
  ] as const)("user_file %s: per-code text, Reference, Upload a different file", async (code, message) => {
    const { sid, card } = await show({ error_kind: "user_file", retries_left: 0, counted: false }, code);
    expect(card).toHaveTextContent(message);
    expect(card).toHaveTextContent(`Reference: ${sid}`);
    const uploadDifferent = within(card).getByRole("link", { name: "Upload a different file" });
    expect(uploadDifferent).toHaveAttribute("data-track", "upload_different");
    expect(uploadDifferent).toHaveAttribute(
      "href",
      `/sessions/new?from=${sid}`,
    );
    expect(card).not.toHaveTextContent("counted toward your limit");
    expect(within(card).queryByRole("button", { name: /Retry/ })).not.toBeInTheDocument();
  });

  it("user_file with counted=true appends the counted sentence", async () => {
    const { card } = await show({ error_kind: "user_file", retries_left: 0, counted: true }, "no_speech");
    expect(card).toHaveTextContent("This counted toward your limit.");
  });

  it("unknown code and no kind falls back to permanent_internal copy", async () => {
    const { sid, card } = await show({}, "some_new_code");
    expect(card).toHaveTextContent(/on our side/);
    expect(card).toHaveTextContent(`Reference: ${sid}`);
    expect(within(card).queryByRole("button", { name: /Retry/ })).not.toBeInTheDocument();
  });

  it("shows the API's message when Retry itself fails", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      server.use(
        http.post(endpoint("/retry"), async ({ request }) => {
          expect(await request.text()).toBe("");
          return HttpResponse.json(
            { schema_version: "0.0.1", status: 409, message: "x", details: [{ code: "invalid_state", message: "x" }], request_id: "req_abc123" } satisfies Schemas["ErrorResponse"],
            { status: 409 },
          );
        }),
      );
      const { card } = await show({ error_kind: "transient", retries_left: 1 });
      await act(async () => void vi.advanceTimersByTime(5000));
      await act(async () => within(card).getByRole("button", { name: "Retry" }).click());
      await waitFor(() => {
        const text = screen.getAllByRole("alert").map((a) => a.textContent).join(" ");
        expect(text).toMatch(/isn't possible at this stage/i);
        expect(text).toContain("Reference: req_abc123");
      });
      expect(track).toHaveBeenCalledExactlyOnceWith("coding_retry", { outcome: "error", reason: "invalid_state" });
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("session page: interview-linked first run (free, works at a full eval cap)", () => {
  const heldAtCap = (linked: boolean) => {
    server.use(respond.usage(usage({ eval: { day: { used: 0, cap: 0, resets_at: now() } } })));
    return session({
      doc: awaiting({ speaker_confirmed: true, rating_submitted: true, error_code: "daily_cap_reached" }),
      detail: { interview_id: linked ? "iv1" : null, free_run: linked }, rating: finalRating("g"),
    });
  };

  it("keeps Start enabled at a full eval cap for an interview-linked session", async () => {
    const sid = heldAtCap(true);
    await open(sid);
    await ready();
    const start = await screen.findByRole("button", { name: "Start" });
    await waitFor(() => expect(getCalls.length).toBeGreaterThan(0)); // the detail (interview_id) loads
    await waitFor(() => expect(start).toBeEnabled());
  });

  it.each(["success", "error"] as const)("tracks the coding start %s", async (outcome) => {
    const sid = heldAtCap(true);
    server.use(http.post(endpoint("/runs"), () => outcome === "success"
      ? HttpResponse.json({ session: { id: sid, status: "running" }, run_id: "private-run" } satisfies Schemas["RunStarted"], { status: 202 })
      : new HttpResponse(null, { status: 500 })));
    await open(sid);
    await ready();
    const start = await screen.findByRole("button", { name: "Start" });
    await waitFor(() => expect(start).toBeEnabled());
    await userEvent.click(start);
    await waitFor(() => expect(track).toHaveBeenCalledExactlyOnceWith(
      "coding_start", outcome === "success" ? { outcome } : { outcome, reason: "other" },
    ));
  });

  it("still disables Start at a full eval cap for a normal session", async () => {
    const sid = heldAtCap(false);
    await open(sid);
    await ready();
    const start = await screen.findByRole("button", { name: "Start" });
    await waitFor(() => expect(start).toBeDisabled());
  });
});

describe("session page: free_run gates Start (review round 2)", () => {

  it("a free interview session held by concurrent_runs keeps Start enabled while cached usage is at the cap", async () => {
    const sid = session({ doc: awaiting(), speakers: speakerView });
    server.use(respond.sessionDetail(sid, sessionDetail({ id: sid, interview_id: "iv1", free_run: true })));
    const { queryClient } = await open(sid);
    const cappedUsage = usage({ eval: { day: { used: 0, cap: 0, resets_at: now() } } });
    server.use(respond.usage(cappedUsage));
    queryClient.setQueryData(["usage"], cappedUsage);
    await ready();
    act(() =>
      statusSource.emit(sid, { ...failedDoc(sid, "concurrent_runs"), state: "awaiting_input", progress: 20 }),
    );
    const start = await screen.findByRole("button", { name: "Start" });
    await waitFor(() => expect(getCalls.length).toBeGreaterThan(0)); // the detail (free_run) loads
    await waitFor(() => expect(start).toBeEnabled());
  });

  it("a voided interview session (free_run false) held at the daily cap keeps Start disabled", async () => {
    const sid = session({ doc: awaiting(), speakers: speakerView });
    server.use(respond.sessionDetail(sid, sessionDetail({ id: sid, interview_id: "iv1", free_run: false })));
    const { queryClient } = await open(sid);
    const cappedUsage = usage({ eval: { day: { used: 0, cap: 0, resets_at: now() } } });
    server.use(respond.usage(cappedUsage));
    queryClient.setQueryData(["usage"], cappedUsage);
    await ready();
    act(() =>
      statusSource.emit(sid, { ...failedDoc(sid, "daily_cap_reached"), state: "awaiting_input", progress: 20 }),
    );
    const start = await screen.findByRole("button", { name: "Start" });
    await waitFor(() => expect(getCalls.length).toBeGreaterThan(0));
    await waitFor(() => expect(start).toBeDisabled());
  });
});

describe("session page: start held by an active run", () => {
  it("shows the concurrent message with Start enabled, not the daily limit or reset time", async () => {
    const sid = session({ doc: awaiting(), speakers: speakerView });
    await open(sid);
    await ready();
    act(() =>
      statusSource.emit(sid, {
        ...failedDoc(sid, "concurrent_runs"),
        state: "awaiting_input",
        progress: 20,
      }),
    );
    await waitFor(() =>
      expect(screen.getByRole("status")).toHaveTextContent(
        "You already have a coding run in progress. Wait for it to finish.",
      ),
    );
    expect(screen.getByRole("status")).not.toHaveTextContent(/limit|start the coding run after/i);
    expect(await screen.findByRole("button", { name: "Start" })).toBeEnabled();
  });
});

describe("transcript speaker gate", () => {
  it.each([false, true])("shows detected labels only when roles are missing (confirmed=%s)", async (confirmed) => {
    const sid = session({ doc: awaiting({ speaker_confirmed: confirmed }), speakers: {
      clinician_speaker: confirmed ? "Alex" : null,
      speakers: [
        { speaker: "Alex", turn_count: 1, samples: ["Let's talk about walking."] },
        { speaker: "Sam", turn_count: 1, samples: ["I want to walk more."] },
      ],
    } });
    await open(sid);
    await ready();
    if (confirmed) {
      expect(screen.queryByRole("heading", { name: "Who is the clinician?" })).toBeNull();
    } else {
      expect(await screen.findByRole("heading", { name: "Speaker Alex" })).toBeInTheDocument();
      expect(screen.getByRole("heading", { name: "Speaker Sam" })).toBeInTheDocument();
      expect(screen.getByText("Let's talk about walking.")).toBeInTheDocument();
    }
  });
});

describe("session page: upload failed", () => {
  const stub = (code: string): SessionStatusDoc =>
    ({ ...failedDoc("x", code), state: "upload_failed", progress: 0, transcript_ready: false, speaker_confirmed: false, rating_submitted: false });

  it("shows UploadFailedView (reason, way back, Reference) when the status is upload_failed", async () => {
    const sid = session();
    await open(sid);
    await ready();
    act(() => statusSource.emit(sid, stub("audio_too_long")));
    const card = await screen.findByRole("alert");
    expect(card).toHaveTextContent("Upload failed: This recording is too long to upload. Upload a shorter recording. Choose a different file.");
    expect(card).toHaveTextContent(`Reference: ${sid}`);
    const chooseFile = screen.getByRole("link", { name: /choose a different file/i });
    expect(chooseFile).toHaveAttribute("href", "/sessions/new");
    expect(chooseFile).toHaveAttribute("data-track", "upload_different");
    expect(screen.queryByRole("button", { name: /delete session/i })).not.toBeInTheDocument();
  });

  it("a stale link whose stub exists shows the same view", async () => {
    // The status listener's first snapshot is the stub doc (the session itself is gone: GET would 404).
    setStatusListener({
      subscribe(_id, onStatus) {
        queueMicrotask(() => onStatus(stub("audio_unreadable")));
        return () => {};
      },
    });
    server.use(http.get(`${apiBaseUrl()}/sessions/s_gone`, () => HttpResponse.json({
      schema_version: "0.0.1", status: 404, message: "gone", request_id: "r", details: [{ code: "not_found", message: "gone" }],
    } satisfies Schemas["ErrorResponse"], { status: 404 })));
    await open("s_gone");
    expect(await screen.findByRole("alert")).toHaveTextContent(/^Upload failed: We couldn't read this audio file/);
  });

  it("a stale link without a stub shows generic not-found copy (no upload blame, C7) with a way to start a new session", async () => {
    missing("s_nope");
    await open("s_nope");
    const card = await screen.findByRole("alert", undefined, { timeout: 4000 });
    expect(card).toHaveTextContent("We couldn't find this session. It may have been deleted, or the link may be mistyped.");
    expect(card).not.toHaveTextContent(/upload/i);
    expect(screen.getByRole("link", { name: /start a new session/i })).toHaveAttribute("href", "/sessions/new");
  });
});

describe("session page: cancel", () => {
  const link = () => screen.getByRole("button", { name: "Cancel session" });
  const confirm = async () => {
    await userEvent.click(link());
    const dlg = await screen.findByRole("alertdialog", { name: "Cancel this session?" });
    return dlg;
  };
  const confirmBtn = (dlg: HTMLElement) => within(dlg).getByRole("button", { name: "Cancel session" });

  it("link is red and shown only in the seven states", async () => {
    const sid = session();
    await open(sid);
    await ready();
    expect(link()).toHaveClass("text-destructive");
    for (const state of ["report_ready", "failed", "cancelled"] as const) {
      act(() => statusSource.emit(sid, { ...failedDoc(sid, "x"), state }));
      await waitFor(() => expect(screen.queryByRole("button", { name: "Cancel session" })).not.toBeInTheDocument());
    }
  });

  it("variant A copy before transcription, variant B once it started", async () => {
    const sid = session({ doc: snapshot({ state: "validating", progress: 10 }) });
    await open(sid);
    await ready();
    let dlg = await confirm();
    expect(dlg).toHaveTextContent("Your upload stays until you delete the session. This won't count toward your limit.");
    await userEvent.click(within(dlg).getByRole("button", { name: "Keep processing" }));
    emit(snapshot({ state: "transcribing", progress: 20 }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Transcribing the recording."));
    dlg = await confirm();
    expect(dlg).toHaveTextContent("Transcription has started, so this counts toward your daily limit.");
  });

  it("confirm shows Cancelling… with a spinner, then the not-counted message", async () => {
    const sid = session({ doc: snapshot({ state: "validating", progress: 10 }) });
    let release!: () => void;
    server.use(
      http.post(endpoint("/cancel"), async ({ request }) => {
        expect(await request.text()).toBe("");
        await new Promise<void>((r) => (release = r));
        return HttpResponse.json({ counted: false } satisfies Schemas["CancelResult"]);
      }),
    );
    await open(sid);
    await ready();
    await userEvent.click(confirmBtn(await confirm()));
    const busy = await screen.findByRole("button", { name: /Cancelling…/ });
    expect(busy).toBeDisabled();
    expect(busy).toHaveAttribute("aria-busy", "true");
    expect(busy.querySelector('[data-slot="spinner"]')).not.toBeNull();
    act(() => release());
    expect(await screen.findByRole("heading", { name: "Cancelled" })).toBeInTheDocument();
    expect(screen.getByText("Session cancelled. This did not count toward your limit.")).toBeInTheDocument();
    expect(track).toHaveBeenCalledExactlyOnceWith("session_cancel", { outcome: "success" });
  });

  it("a counted cancel says so, and a reload shows the persisted message", async () => {
    const sid = session({ doc: awaiting(), speakers: speakerView });
    await open(sid);
    await ready();
    cancelResponse(true);
    await userEvent.click(confirmBtn(await confirm()));
    expect(await screen.findByText("Session cancelled. This counted toward your limit.")).toBeInTheDocument();
    cleanup();
    session({ doc: awaiting({ state: "cancelled", counted: true }) });
    await open(sid);
    expect(await screen.findByText("Session cancelled. This counted toward your limit.")).toBeInTheDocument();
  });

  it("the cancelled view offers Delete, and no rating, speaker gate, retry or cancel link", async () => {
    const sid = session({ doc: awaiting(), speakers: speakerView });
    await open(sid);
    await ready();
    cancelResponse(true);
    await userEvent.click(confirmBtn(await confirm()));
    await screen.findByRole("heading", { name: "Cancelled" });
    expect(screen.getByRole("button", { name: "Delete session" })).toBeInTheDocument();
    for (const name of [/cancel session/i, /start/i, /retry/i, /submit/i, /confirm/i]) {
      expect(screen.queryByRole("button", { name })).not.toBeInTheDocument();
    }
    expect(screen.queryByRole("heading", { name: /rating|speaker/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Progress" })).not.toBeInTheDocument();
    expect(screen.queryByText(/retry/i)).not.toBeInTheDocument();
  });

  it("deleting a cancelled session confirms, calls DELETE and returns to the list", async () => {
    const sid = session({ doc: awaiting(), speakers: speakerView });
    const { router } = await open(sid);
    await ready();
    cancelResponse(true);
    await userEvent.click(confirmBtn(await confirm()));
    await screen.findByRole("heading", { name: "Cancelled" });
    const deletes = deleteResponse();
    await userEvent.click(screen.getByRole("button", { name: "Delete session" }));
    expect(screen.getByRole("alertdialog", { name: "Delete this session?" })).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Delete permanently" }));
    await waitFor(() => expect(here(router)).toBe("/sessions"));
    expect(deletes).toEqual(["DELETE"]);
  });

  it("tracks a failed session deletion without its identifier", async () => {
    const sid = session({ doc: snapshot({ state: "cancelled", counted: null }) });
    server.use(http.delete(endpoint(), () => new HttpResponse(null, { status: 500 })));
    await open(sid);
    await userEvent.click(await screen.findByRole("button", { name: "Delete session" }));
    const dialog = screen.getByRole("alertdialog", { name: "Delete this session?" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Delete permanently" }));
    await within(dialog).findByRole("alert");
    expect(track).toHaveBeenCalledExactlyOnceWith("session_delete", { outcome: "error", reason: "other" });
  });

  it("an omitted counted shows no sentence", async () => {
    const sid = session();
    await open(sid);
    await ready();
    act(() => statusSource.emit(sid, { ...failedDoc(sid, "x"), state: "cancelled", counted: null }));
    expect(await screen.findByRole("heading", { name: "Cancelled" })).toBeInTheDocument();
    expect(screen.queryByText(/Session cancelled/)).not.toBeInTheDocument();
  });

  it("a 500 shows the error card with Reference and the link returns", async () => {
    const sid = session({ doc: snapshot({ state: "validating", progress: 10 }) });
    server.use(http.post(endpoint("/cancel"), async ({ request }) => {
      expect(await request.text()).toBe("");
      return new HttpResponse(null, { status: 500 });
    }));
    await open(sid);
    await ready();
    await userEvent.click(confirmBtn(await confirm()));
    const card = await screen.findByRole("alert");
    expect(card).toHaveTextContent("We couldn't cancel this session. Try again.");
    expect(track).toHaveBeenCalledExactlyOnceWith("session_cancel", { outcome: "error", reason: "other" });
    expect(card).toHaveTextContent(`Reference: ${sid}`);
    expect(link()).toBeEnabled();
    expect(screen.queryByRole("heading", { name: "Cancelled" })).not.toBeInTheDocument();
  });

  it("a 409 shows the already-finished copy and the page follows the live status", async () => {
    const sid = session({ doc: snapshot({ state: "validating", progress: 10 }) });
    server.use(
      http.post(endpoint("/cancel"), async ({ request }) => {
        expect(await request.text()).toBe("");
        return HttpResponse.json({ schema_version: "0.0.1", status: 409, message: "x", details: [{ code: "invalid_state", message: "x" }], request_id: "r" } satisfies Schemas["ErrorResponse"], { status: 409 });
      }),
    );
    const { router } = await open(sid);
    await ready();
    await userEvent.click(confirmBtn(await confirm()));
    expect(await screen.findByRole("alert")).toHaveTextContent("This session already finished or failed.");
    report();
    act(() => statusSource.emit(sid, { ...failedDoc(sid, "x"), state: "report_ready", latest_report_version: 1 }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Cancel session" })).not.toBeInTheDocument());
    await waitFor(() => expect(here(router)).toBe(`/sessions/${sid}/reports/1`));
  });
});

describe("session page: processing screen", () => {
  const emit = (sid: string, patch: Partial<SessionStatusDoc>) =>
    act(() => statusSource.emit(sid, { ...failedDoc(sid, "x"), error_code: null, ...patch }));
  const bar = () => screen.queryByRole("progressbar", { name: "Overall progress" });
  const slot = () => document.querySelector('[data-slot="cancel"]');
  const CANCELLABLE = ["created", "uploading", "upload_incomplete", "validating", "transcribing", "awaiting_input", "running"] as const;

  it("shows the hint per phase, outside the live region", async () => {
    const sid = session();
    await open(sid);
    const status = await ready();
    const cases: [SessionStatusDoc["state"], RegExp][] = [
      ["created", /Keep this tab open until upload finishes/],
      ["uploading", /Keep this tab open until upload finishes/],
      ["awaiting_input", /We'll wait here for your choice/],
    ];
    for (const [state, re] of cases) {
      emit(sid, { state });
      expect(await screen.findByText(re)).toBeInTheDocument();
      expect(status).not.toHaveTextContent(re);
      expect(screen.getAllByText(re)).toHaveLength(1);
    }
  });

  it("shows bar, N% and Elapsed from created through transcribing; none at report_ready, failed, cancelled", async () => {
    const sid = session();
    await open(sid);
    await ready();
    const startedAt = new Date(Date.now() - 65_000).toISOString();
    for (const state of ["created", "uploading", "transcribing"] as const) {
      emit(sid, { state, progress: 10, started_at: startedAt, stage_started_at: startedAt, progress_next: 40 });
      await waitFor(() => expect(state && bar()).toBeInTheDocument());
      expect(screen.getByText(/^\d+%$/)).toBeInTheDocument();
      expect(screen.getByText(/Elapsed \d+:\d\d/)).toBeInTheDocument();
    }
    for (const state of ["report_ready", "failed", "cancelled"] as const) {
      emit(sid, { state, progress: 100 });
      await waitFor(() => expect(bar()).not.toBeInTheDocument());
      expect(screen.queryByText(/^\d+%$/)).not.toBeInTheDocument();
      expect(screen.queryByText(/Elapsed/)).not.toBeInTheDocument();
    }
  });

  it("bar has an accessible name, value and valuetext, outside the live region", async () => {
    const sid = session();
    await open(sid);
    const status = await ready();
    emit(sid, { state: "awaiting_input", progress: 40 });
    await waitFor(() => expect(bar()).toBeInTheDocument());
    expect(bar()).toHaveAttribute("value", "40");
    expect(bar()).toHaveAttribute("max", "100");
    expect(bar()).toHaveAttribute("aria-valuetext", "40 percent");
    expect(status.contains(bar())).toBe(false);
    expect(status.closest("[aria-live]")?.contains(bar())).toBeFalsy();
  });

  it("marks the current step with In progress, a spinner and the accent; done has a check; pending is muted", async () => {
    const sid = session();
    await open(sid);
    await ready();
    emit(sid, { state: "transcribing", progress: 20, transcript_ready: false, speaker_confirmed: false, rating_submitted: false });
    await waitFor(() => expect(stepItem("Transcribe")).toHaveAttribute("data-status", "current"));
    const cur = stepItem("Transcribe");
    expect(within(cur).getByText("In progress")).toBeVisible();
    expect(cur).toHaveClass("text-primary", "border-primary");
    expect(cur.querySelector('[data-slot="spinner"]')).not.toBeNull();
    const done = stepItem("Upload");
    expect(done).toHaveClass("text-score-good");
    expect(done.querySelector('[data-slot="step-check"]')).not.toBeNull();
    expect(stepItem("Report")).toHaveClass("text-muted-foreground");
    emit(sid, { state: "failed", error_code: "transcription_failed", transcript_ready: false });
    await waitFor(() => expect(stepItem("Transcribe")).toHaveAttribute("data-status", "failed"));
    expect(stepItem("Transcribe")).toHaveClass("text-destructive");
  });

  it("spinner honours reduced motion: spin is motion-safe only", async () => {
    const sid = session();
    await open(sid);
    await ready();
    emit(sid, { state: "transcribing" });
    await waitFor(() => expect(stepItem("Transcribe").querySelector('[data-slot="spinner"]')).not.toBeNull());
    const tokens = stepItem("Transcribe").querySelector('[data-slot="spinner"]')!.className.split(/\s+/);
    expect(tokens).not.toContain("animate-spin");
    expect(tokens).toContain("motion-safe:animate-spin");
  });

  it("keeps the live-region text unchanged across ticks and progress changes", async () => {
    const sid = session();
    await open(sid);
    const status = await ready();
    const startedAt = new Date(Date.now() - 65_000).toISOString();
    emit(sid, { state: "transcribing", progress: 20, progress_next: 40, started_at: startedAt, stage_started_at: startedAt });
    await waitFor(() => expect(status).toHaveTextContent("Transcribing the recording."));
    const elapsed = () => screen.getByText(/Elapsed \d+:\d\d/).textContent;
    const before = elapsed();
    let mutations = 0;
    const obs = new MutationObserver((m) => (mutations += m.length));
    obs.observe(status, { subtree: true, childList: true, characterData: true, attributes: true });
    await waitFor(() => expect(elapsed()).not.toBe(before), { timeout: 3000 });
    emit(sid, { state: "transcribing", progress: 30, progress_next: 40, started_at: startedAt, stage_started_at: startedAt });
    await waitFor(() => expect(Number(bar()!.getAttribute("value"))).toBeGreaterThanOrEqual(30));
    obs.disconnect();
    expect(mutations).toBe(0);
    expect(status).toHaveTextContent("Transcribing the recording.");
  });

  it("renders the cancel slot (left-aligned, below the steps) for every cancellable state and no other", async () => {
    const sid = session();
    await open(sid);
    await ready();
    for (const state of CANCELLABLE) {
      emit(sid, { state });
      await waitFor(() => expect(slot()).not.toBeNull());
      expect(slot()).toHaveClass("justify-start");
      const link = within(slot() as HTMLElement).getByRole("button", { name: "Cancel session" });
      expect(link).toHaveClass("text-destructive");
      expect(link).not.toHaveClass("text-primary");
      expect(progress().compareDocumentPosition(slot()!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    }
    for (const state of ["report_ready", "failed"] as const) {
      emit(sid, { state });
      await waitFor(() => expect(slot()).toBeNull());
    }
  });
});

describe("session page: input locks", () => {
  it.each(["running", "failed", "report_ready"] as const)("hides the goal form and the unconfirmed speaker gate in %s", async (state) => {
    const sid = session({ doc: awaiting(), speakers: speakerView });
    await open(sid);
    await screen.findByRole("list", { name: "Speakers" });
    act(() => statusSource.emit(sid, { ...failedDoc(sid, "x"), state, speaker_confirmed: false, rating_submitted: false }));
    await waitFor(() => expect(document.querySelector('[data-slot="speaker-gate"]')).toBeNull());
    expect(screen.queryByLabelText("Change goal")).not.toBeInTheDocument();
  });
});
