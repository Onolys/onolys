import { screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { SessionStatusDoc } from "@/api/statusListener";
import { http, HttpResponse } from "msw";
import { apiBaseUrl } from "@/api/client";
import type { components } from "@/api/schema";
import { enableStrictServer, server } from "tests/helpers/server";
import { statusDoc } from "tests/helpers/statusSource";
import { renderPage } from "tests/helpers/renderPage";
import { uidForEmail } from "tests/helpers/renderApp";
import { RatingCardSlot, SpeakerGateSlot } from "@/features/session/slots";

const UID = uidForEmail("rater@clinic.org");
const USER = { email: "rater@clinic.org", verified: true };

enableStrictServer();
const SID = "slot-session";
const rating: components["schemas"]["RatingView"] = {
  draft: { card: { change_goal: "Saved change goal" }, updated_at: "2026-11-24T10:00:00.000Z" },
};
const speakers: components["schemas"]["SpeakersView"] = {
  clinician_speaker: null,
  speakers: [0, 1].map((index) => ({ speaker: `spk_${index}`, turn_count: 3, samples: ["First line", "Second line", "Third line"] })),
};
beforeEach(() => server.use(
  http.get(`${apiBaseUrl()}/sessions/${SID}/rating`, () => HttpResponse.json(rating)),
  http.get(`${apiBaseUrl()}/sessions/${SID}/speakers`, () => HttpResponse.json(speakers)),
));
const failed = (extra: Partial<SessionStatusDoc>): SessionStatusDoc => statusDoc({
  uid: UID, state: "failed", progress: 40, error_code: "transcription_failed",
  error_kind: "transient", retries_left: 1, transcript_ready: true, ...extra,
});
const mount = (sid: string, doc: SessionStatusDoc) => renderPage(<SpeakerGateSlot sessionId={sid} doc={doc} />, "/x", { user: USER });

afterEach(() => vi.unstubAllEnvs());

describe("speaker gate slot: first confirmation only", () => {
  it("shows the gate for a ready, unconfirmed transcript awaiting input", async () => {
    await mount(SID, failed({ state: "awaiting_input", error_code: null, error_kind: null }));
    expect(await screen.findAllByRole("button", { name: "This is the clinician" })).toHaveLength(2);
  });

  it.each([
    { state: "awaiting_input", speaker_confirmed: true },
    { state: "awaiting_input", transcript_ready: false },
    { state: "failed", error_kind: "transient" },
    { state: "failed", error_kind: "permanent_internal" },
    { state: "running" },
    { state: "report_ready" },
    { state: "transcribing" },
    { state: "deleting" },
  ] satisfies Partial<SessionStatusDoc>[])("hides the gate for %j", async (patch) => {
    await mount(SID, failed(patch));
    expect(document.querySelector('[data-slot="speaker-gate"]')).toBeNull();
    expect(screen.queryByRole("button", { name: "Change who the clinician is" })).not.toBeInTheDocument();
  });
});

describe("rating card slot: locked inputs", () => {
  it.each([
    { state: "awaiting_input", rating_submitted: true },
    { state: "running" },
    { state: "failed" },
    { state: "report_ready" },
  ] satisfies Partial<SessionStatusDoc>[])("locks the card for %j", async (patch) => {
    vi.stubEnv("VITE_RATING_ENABLED", "true");
    const sid = SID;
    await renderPage(<RatingCardSlot sessionId={sid} doc={failed(patch)} />, "/x", { user: USER });
    expect(await screen.findByLabelText("Change goal")).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Submit rating" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /No rating/ })).not.toBeInTheDocument();
  });

  it("keeps an unsubmitted awaiting-input card editable", async () => {
    vi.stubEnv("VITE_RATING_ENABLED", "true");
    const sid = SID;
    await renderPage(<RatingCardSlot sessionId={sid} doc={failed({ state: "awaiting_input" })} />, "/x", { user: USER });
    expect(await screen.findByLabelText("Change goal")).toBeEnabled();
    expect(screen.getByRole("button", { name: "Submit rating" })).toBeEnabled();
  });
});

describe.each([undefined, "false"])("rating-disabled slot: locked change goal (flag %s)", (flag) => {
  it.each(["running", "failed", "report_ready", "deleting"] as const)("hides the goal fallback in %s", async (state) => {
    vi.stubEnv("VITE_RATING_ENABLED", flag);
    const sid = SID;
    await renderPage(<RatingCardSlot sessionId={sid} doc={failed({ state })} />, "/x", { user: USER });
    expect(document.querySelector('[data-slot="rating-fallback"]')).toBeNull();
    expect(screen.queryByLabelText("Change goal")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Continue" })).not.toBeInTheDocument();
  });

  it("keeps the unsubmitted awaiting-input goal editable", async () => {
    vi.stubEnv("VITE_RATING_ENABLED", flag);
    const sid = SID;
    await renderPage(<RatingCardSlot sessionId={sid} doc={failed({ state: "awaiting_input" })} />, "/x", { user: USER });
    expect(await screen.findByLabelText("Change goal")).toBeEnabled();
    expect(await screen.findByDisplayValue("Saved change goal")).toBeEnabled();
    expect(screen.getByRole("button", { name: "Continue" })).toBeEnabled();
  });
});
