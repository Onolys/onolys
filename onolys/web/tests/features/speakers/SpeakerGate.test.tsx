import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { track } from "@/app/analytics";
import { apiBaseUrl } from "@/api/client";
import type { components } from "@/api/schema";
import type { SessionStatusDoc } from "@/api/statusListener";
import { drinkingSampleReport, drinkingSampleTurns } from "@/features/report/sample";
import { server } from "tests/helpers/server";
import { respond, reportView, sessionDetail, uploadLimits, usage } from "tests/helpers/api";
import { statusDoc, statusSource } from "tests/helpers/statusSource";
import { renderApp, uidForEmail } from "tests/helpers/renderApp";

vi.mock(import("@/app/analytics"), async (load) => ({ ...await load(), track: vi.fn() }));
beforeEach(() => vi.mocked(track).mockClear());

const UID = uidForEmail("rater@clinic.org");
const USER = { email: "rater@clinic.org", verified: true };

afterEach(() => server.events.removeAllListeners());
type Schemas = components["schemas"];
const SID = "speaker-session";
const endpoint = (path: string) => `${apiBaseUrl()}/sessions/${SID}${path}`;
const awaitingDoc = (patch: Partial<SessionStatusDoc> = {}) => statusDoc({
  uid: UID, state: "awaiting_input", progress: 40, transcript_ready: true,
  updated_at: new Date().toISOString(), ...patch,
});
const speakers = (count = 2): Schemas["SpeakersView"] => ({
  clinician_speaker: null,
  speakers: Array.from({ length: count }, (_, index) => ({
    speaker: `spk_${index}`, turn_count: 3, samples: ["First sample line", "Second sample line", "Third sample line"],
  })),
});
const confirmResponse = (speaker: string): Schemas["ConfirmResponse"] => ({
  session: { id: SID, status: "awaiting_input" }, clinician_speaker: speaker,
});
const open = async (doc = awaitingDoc(), speakerView = speakers()) => {
  const rating: Schemas["RatingView"] = {
    draft: { card: { change_goal: "Saved change goal" }, updated_at: "2026-11-24T10:00:00.000Z" },
  };
  server.use(
    respond.sessionDetail(SID, sessionDetail({ id: SID, title: "Speaker practice", status: doc.state === "upload_failed" ? "failed" : doc.state })),
    respond.usage(usage()), respond.uploadLimits(uploadLimits()),
    http.get(endpoint("/rating"), () => HttpResponse.json(rating)),
    http.get(endpoint("/speakers"), () => HttpResponse.json(speakerView)),
  );
  statusSource.emit(SID, doc);
  const rendered = await renderApp(`/sessions/${SID}`, { user: USER });
  if (!doc.rating_submitted && (doc.state === "created" || doc.state === "awaiting_input")) {
    await screen.findByDisplayValue("Saved change goal");
  }
  await waitFor(() => expect(rendered.queryClient.isFetching()).toBe(0));
  return rendered;
};
const cards = async () => {
  const ul = await screen.findByRole("list", { name: "Speakers" });
  return within(ul)
    .getAllByRole("listitem")
    .filter((li) => li.parentElement === ul);
};
describe("speaker gate", () => {
  it("is hidden until the transcript is ready", async () => {
    await open(awaitingDoc({ state: "created", transcript_ready: false, progress: 0 }));
    await screen.findByRole("list", { name: "Progress" });
    expect(screen.queryByRole("list", { name: "Speakers" })).not.toBeInTheDocument();
  });

  it("2 speakers: a card each with 3 sample lines and no 'everyone else' note", async () => {
    await open();
    const list = await cards();
    expect(list).toHaveLength(2);
    for (const c of list) {
      expect(within(c).getAllByRole("listitem")).toHaveLength(3);
      expect(within(c).getByRole("button", { name: "This is the clinician" })).toBeEnabled();
    }
    expect(screen.queryByText(/everyone else is the client/i)).not.toBeInTheDocument();
  });

  it("3 speakers: all listed, with the 'everyone else is the client' note", async () => {
    await open(awaitingDoc(), speakers(3));
    expect(await cards()).toHaveLength(3);
    expect(screen.getByText(/everyone else is the client/i)).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "This is the clinician" })).toHaveLength(3);
  });

  it("confirm posts the chosen speaker and the gate goes away", async () => {
    const user = userEvent.setup();
    const requests: { path: string; body: unknown }[] = [];
    server.use(http.post(endpoint("/speakers/confirm"), async ({ request }) => {
      requests.push({ path: new URL(request.url).pathname, body: await request.json() });
      return HttpResponse.json(confirmResponse("spk_1"), { status: 202 });
    }));
    await open();
    const list = await cards();
    await user.click(within(list[1]).getByRole("button", { name: "This is the clinician" }));
    await waitFor(() => expect(requests).toEqual([{ path: `/v1/sessions/${SID}/speakers/confirm`, body: { clinician_speaker: "spk_1" } }]));
    expect(screen.getByRole("list", { name: "Speakers" })).toBeInTheDocument();
    await waitFor(() => expect(track).toHaveBeenCalledExactlyOnceWith("speaker_confirm", { outcome: "success" }));
    await act(async () => statusSource.emit(SID, awaitingDoc({ speaker_confirmed: true })));
    await waitFor(() => expect(screen.queryByRole("list", { name: "Speakers" })).not.toBeInTheDocument());
  });

  it("shows friendly numbered labels, never the raw speaker id (C9)", async () => {
    await open();
    const list = await cards();
    expect(within(list[0]).getByRole("heading", { level: 3, name: "Speaker 1" })).toBeInTheDocument();
    expect(within(list[1]).getByRole("heading", { level: 3, name: "Speaker 2" })).toBeInTheDocument();
    expect(screen.queryByText(/spk_\d/)).not.toBeInTheDocument();
  });

  it("stays locked after a successful confirm until the status doc moves on", async () => {
    const user = userEvent.setup();
    let posts = 0;
    // The API accepts but the status doc has not moved yet: the gate must not re-enable.
    server.use(
      http.post(endpoint("/speakers/confirm"), () => {
        posts++;
        return HttpResponse.json(confirmResponse("spk_0"), { status: 202 });
      }),
    );
    await open();
    const list = await cards();
    await user.click(within(list[0]).getByRole("button", { name: "This is the clinician" }));
    await waitFor(() => expect(posts).toBe(1));
    await act(async () => {});
    for (const b of screen.getAllByRole("button", { name: "This is the clinician" })) expect(b).toBeDisabled();
  });

  it("works from the keyboard", async () => {
    const user = userEvent.setup();
    const requests: unknown[] = [];
    server.use(http.post(endpoint("/speakers/confirm"), async ({ request }) => {
      requests.push({ path: new URL(request.url).pathname, body: await request.json() });
      return HttpResponse.json(confirmResponse("spk_0"), { status: 202 });
    }));
    await open();
    const list = await cards();
    const btn = within(list[0]).getByRole("button", { name: "This is the clinician" });
    act(() => btn.focus());
    await user.keyboard("{Enter}");
    await waitFor(() => expect(requests).toEqual([{ path: `/v1/sessions/${SID}/speakers/confirm`, body: { clinician_speaker: "spk_0" } }]));
  });

  it("renders sample lines as text only", async () => {
    const evil = '<img src=x onerror="alert(1)"><b>bold</b>';
    await open(awaitingDoc(), {
      speakers: [
        { speaker: "spk_0", turn_count: 1, samples: [evil] },
        { speaker: "spk_1", turn_count: 1, samples: ["fine"] },
      ],
      clinician_speaker: null,
    });
    await cards();
    expect(screen.getByText(evil)).toBeInTheDocument();
    expect(document.querySelector('[data-slot="speaker-gate"] img, [data-slot="speaker-gate"] b')).toBeNull();
  });

  it("shows the API's message when confirming fails", async () => {
    const user = userEvent.setup();
    server.use(
      http.post(endpoint("/speakers/confirm"), () =>
        HttpResponse.json(
          { schema_version: "0.0.1", status: 409, message: "Not now.", request_id: "req_9", details: [{ code: "invalid_state", message: "Not now." }] } satisfies Schemas["ErrorResponse"],
          { status: 409 },
        ),
      ),
    );
    await open();
    const list = await cards();
    await user.click(within(list[0]).getByRole("button", { name: "This is the clinician" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Speakers" })).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("That isn't possible at this stage of the session.");
    expect(track).toHaveBeenCalledExactlyOnceWith("speaker_confirm", { outcome: "error", reason: "invalid_state" });
    for (const button of screen.getAllByRole("button", { name: "This is the clinician" })) expect(button).toBeEnabled();
  });
});

describe("clinician choice is final", () => {
  it.each([undefined, "fail-transient", "fail-code"])("does not offer speaker changes after the first run (%s)", async (title) => {
    const mutations: string[] = [];
    server.events.on("request:start", ({ request }) => {
      if (new URL(request.url).pathname.startsWith(`/v1/sessions/${SID}/`) && request.method !== "GET") mutations.push(request.method);
    });
    const completed = title === undefined;
    const transcript: Schemas["TranscriptView"] = { turns: drinkingSampleTurns };
    if (completed) server.use(
      respond.reportView(SID, 1, reportView({ report: drinkingSampleReport as unknown as Record<string, unknown> })),
      http.get(endpoint("/transcript"), () => HttpResponse.json(transcript)),
    );
    const { queryClient } = await open(awaitingDoc({
      state: completed ? "report_ready" : "failed", speaker_confirmed: true, rating_submitted: true,
      latest_report_version: completed ? 1 : null,
      error_code: title === "fail-transient" ? "transcription_failed" : title === "fail-code" ? "internal_error" : null,
      error_kind: title === "fail-transient" ? "transient" : title === "fail-code" ? "permanent_internal" : null,
      retries_left: title === "fail-transient" ? 1 : 0,
    }));
    if (title === "fail-transient") await screen.findByRole("button", { name: /^Retry/ });
    else if (title === "fail-code") await screen.findByRole("link", { name: "Start a new session" });
    else {
      await screen.findByRole("heading", { level: 1, name: "Report" });
      await screen.findByText("report1");
      await waitFor(() => expect(queryClient.isFetching()).toBe(0));
    }
    expect(screen.queryByRole("list", { name: "Speakers" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Change who the clinician is" })).not.toBeInTheDocument();
    expect(mutations).toEqual([]);
  });
});
