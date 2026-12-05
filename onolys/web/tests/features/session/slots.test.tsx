import { screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import type { SessionStatusDoc } from "@/api/statusListener";
import { http, HttpResponse } from "msw";
import { apiBaseUrl } from "@/api/client";
import type { components } from "@/api/schema";
import { server } from "tests/helpers/server";
import { statusDoc } from "tests/helpers/statusSource";
import { renderPage } from "tests/helpers/renderPage";
import { uidForEmail } from "tests/helpers/renderApp";
import { GoalSlot } from "@/features/session/slots";

const UID = uidForEmail("rater@clinic.org");
const USER = { email: "rater@clinic.org", verified: true };

const SID = "slot-session";
const rating: components["schemas"]["RatingView"] = {
  draft: { card: { change_goal: "Saved change goal" }, updated_at: "2026-11-24T10:00:00.000Z" },
};
beforeEach(() => server.use(
  http.get(`${apiBaseUrl()}/sessions/${SID}/rating`, () => HttpResponse.json(rating)),
));
const failed = (extra: Partial<SessionStatusDoc>): SessionStatusDoc => statusDoc({
  uid: UID, state: "failed", progress: 40, error_code: "transcription_failed",
  error_kind: "transient", retries_left: 1, transcript_ready: true, ...extra,
});
describe("goal slot: change goal recovery", () => {
  it.each(["running", "failed", "report_ready", "deleting"] as const)("hides the goal fallback in %s", async (state) => {
    const sid = SID;
    await renderPage(<GoalSlot sessionId={sid} doc={failed({ state })} />, "/x", { user: USER });
    expect(document.querySelector('[data-slot="rating-fallback"]')).toBeNull();
    expect(screen.queryByLabelText("Change goal")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Continue" })).not.toBeInTheDocument();
  });

  it("keeps the unsubmitted awaiting-input goal editable and prefilled from the draft", async () => {
    const sid = SID;
    await renderPage(<GoalSlot sessionId={sid} doc={failed({ state: "awaiting_input" })} />, "/x", { user: USER });
    expect(await screen.findByLabelText("Change goal")).toBeEnabled();
    expect(await screen.findByDisplayValue("Saved change goal")).toBeEnabled();
    expect(screen.getByRole("button", { name: "Continue" })).toBeEnabled();
  });
});
