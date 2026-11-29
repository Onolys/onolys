import { act, cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { http, HttpResponse } from "msw";
import { apiBaseUrl } from "@/api/client";
import type { components } from "@/api/schema";
import { respond, sessionDetail, uploadLimits } from "tests/helpers/api";
import { enableStrictServer, server } from "tests/helpers/server";
import { statusDoc, statusSource } from "tests/helpers/statusSource";
import { renderApp, uidForEmail } from "tests/helpers/renderApp";
import { renderPage } from "tests/helpers/renderPage";
import { RatingCard } from "@/features/rating/RatingCard";

enableStrictServer();
type Schemas = components["schemas"];
const AT = "2026-11-29T00:00:00.000Z";
const SID = "rating-session";
const ratingUrl = () => `${apiBaseUrl()}/sessions/${SID}/rating`;
const draftSaved: Schemas["RatingSaved"] = { final: false, updated_at: AT };
const acceptDraft = () => server.use(
  http.put(ratingUrl(), () => HttpResponse.json(draftSaved), { once: true }),
);
// Clicking Submit first blurs the form and flushes the draft, then sends the final card.
const acceptFinal = (body: Schemas["RatingSaved"]) => server.use(
  http.put(ratingUrl(), () => HttpResponse.json(draftSaved), { once: true }),
  http.put(ratingUrl(), () => HttpResponse.json(body), { once: true }),
);
const ratingStep = () => screen.getByRole("list", { name: "Progress" }).querySelectorAll("li")[3];

const EMAIL = "rater@clinic.org";
const UID = uidForEmail("rater@clinic.org");
const USER = { email: EMAIL, verified: true };

interface Put {
  body: Schemas["RatingRequest"];
  keepalive: boolean;
}
let puts: Put[] = [];
let pending: Promise<unknown>[] = [];
beforeEach(() => {
  vi.stubEnv("VITE_RATING_ENABLED", "true"); // the card only mounts with the flag on
  puts = [];
  pending = [];
  // Spy above msw: the interceptor rebuilds requests, so `keepalive` is only visible here.
  const real = globalThis.fetch;
  vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
    if (input instanceof Request && input.method === "PUT" && new URL(input.url).pathname.endsWith("/rating")) {
      const keepalive = input.keepalive;
      pending.push(input.clone().json().then((body) => void puts.push({ body, keepalive })));
    }
    const response = real(input, init);
    pending.push(response);
    return response;
  });
});
afterEach(async () => {
  // Each editing case flushes before cleanup; also await captured request completion.
  cleanup();
  try {
    await Promise.all(pending);
  } finally {
    vi.useRealTimers();
    vi.restoreAllMocks();
    vi.unstubAllEnvs();
  }
});

const newSession = (rating: Schemas["RatingView"] = {}) => {
  statusSource.emit(SID, statusDoc({ uid: UID, updated_at: new Date().toISOString() }));
  server.use(
    respond.sessionDetail(SID, sessionDetail({ id: SID })),
    respond.uploadLimits(uploadLimits()),
    http.get(ratingUrl(), () => HttpResponse.json(rating)),
  );
  return SID;
};
const open = async (sid: string) => {
  const view = await renderApp(`/sessions/${sid}`, { user: USER });
  await screen.findByLabelText("Change goal");
  return view;
};
const setValue = (label: string | RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

describe("rating card: layout", () => {
  it("shows the goal, span, four globals, ten codes and a separate notes box that is not parsed", async () => {
    await open(newSession());
    expect(screen.getByLabelText("Change goal")).toBeInTheDocument();
    expect(screen.getByLabelText(/coded from/i)).toBeInTheDocument();
    for (const g of ["Cultivating Change Talk", "Softening Sustain Talk", "Partnership", "Empathy"]) {
      expect(screen.getByLabelText(`${g} score`)).toBeInTheDocument();
      expect(screen.getByLabelText(`${g} reason`)).toBeInTheDocument();
    }
    expect(screen.getAllByLabelText(/ count$/)).toHaveLength(10);
    expect(screen.getByLabelText("Additional notes / evaluation reasoning")).toBeInTheDocument();
    expect(screen.getByText(/not parsed/i)).toBeInTheDocument();
    // The upload slot (resume-without-job, e49995e) may show a file input on a "created" session; the card itself has none.
    const form = document.querySelector('form[aria-labelledby="rating-heading"]');
    expect(form).not.toBeNull();
    expect(form?.querySelector('input[type="file"]')).toBeNull();
  });
});

describe("rating card: soft caps", () => {
  it("warns past 1,000 and 3,000 characters without blocking typing or submitting", async () => {
    acceptDraft();
    await open(newSession());
    setValue("Change goal", "goal");
    setValue("Empathy reason", "x".repeat(1001));
    expect(screen.getByLabelText("Empathy reason")).toHaveValue("x".repeat(1001));
    expect(screen.getByText(/1,001 \/ 1,000/)).toHaveAttribute("data-over", "true");
    setValue("Additional notes / evaluation reasoning", "y".repeat(3001));
    expect(screen.getByText(/3,001 \/ 3,000/)).toHaveAttribute("data-over", "true");
    expect(screen.getByRole("button", { name: "Submit rating" })).toBeEnabled();
    expect(screen.getByRole("button", { name: /No rating/ })).toBeEnabled();
    window.dispatchEvent(new Event("pagehide"));
    await screen.findByText("Draft saved");
  });

  it("shows a quiet counter under the limit", async () => {
    acceptDraft();
    await open(newSession());
    setValue("Empathy reason", "abc");
    expect(screen.getByText(/3 \/ 1,000/)).toHaveAttribute("data-over", "false");
    window.dispatchEvent(new Event("pagehide"));
    await screen.findByText("Draft saved");
  });
});

describe("rating card: autosave", () => {
  it("saves a draft on blur, shows 'Draft saved', and never satisfies the run gate", async () => {
    acceptDraft();
    const sid = newSession();
    await open(sid);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Change goal"), "Cut down");
    await user.tab();
    expect(await screen.findByText("Draft saved")).toBeInTheDocument();
    expect(puts).toHaveLength(1);
    expect(puts[0].body).toMatchObject({ final: false, card: { change_goal: "Cut down" } });
    expect(puts[0].body.final).toBe(false);
    expect(ratingStep()).toHaveAttribute("data-status", "pending");
  });

  it("flushes with keepalive when the page is hidden", async () => {
    acceptDraft();
    const sid = newSession();
    await open(sid);
    setValue("Change goal", "On leave");
    window.dispatchEvent(new Event("pagehide"));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0].keepalive).toBe(true);
    expect(puts[0].body.final).toBe(false);
    await Promise.all(pending);
  });

  it("restores every field from the draft after a reload", async () => {
    acceptDraft();
    const sid = newSession();
    await open(sid);
    setValue("Change goal", "Cut down");
    setValue(/coded from/i, "01:00");
    setValue(/coded to/i, "09:30");
    setValue("Partnership score", "4");
    setValue("Partnership reason", "collaborative");
    setValue("Question count", "7");
    setValue("Additional notes / evaluation reasoning", "free text");
    fireEvent.blur(screen.getByLabelText("Question count"));
    await screen.findByText("Draft saved");
    const card: Schemas["DraftRating"]["card"] = {
      change_goal: "Cut down", coded_span: { from_s: 60, to_s: 570 },
      globals: { partnership: { score: 4, reason: "collaborative" } },
      counts: { question: { count: 7 } }, notes: "free text",
    };
    expect(puts[0].body).toEqual({ final: false, card });
    cleanup();
    const restored: Schemas["RatingView"] = { draft: { card, updated_at: AT } };
    server.use(http.get(ratingUrl(), () => HttpResponse.json(restored)));

    await open(sid);
    await waitFor(() => expect(screen.getByLabelText("Change goal")).toHaveValue("Cut down"));
    expect(screen.getByLabelText(/coded from/i)).toHaveValue("01:00");
    expect(screen.getByLabelText(/coded to/i)).toHaveValue("09:30");
    expect(screen.getByLabelText("Partnership score")).toHaveValue("4");
    expect(screen.getByLabelText("Partnership reason")).toHaveValue("collaborative");
    expect(screen.getByLabelText("Question count")).toHaveValue(7);
    expect(screen.getByLabelText("Additional notes / evaluation reasoning")).toHaveValue("free text");
  });

  it("restores the last final card when there is no newer draft", async () => {
    const sid = newSession({ final: { rating_id: "rating-final", no_rating: false, card: { change_goal: "Final goal", globals: { cct: { score: 2 } } } } });
    await open(sid);
    await waitFor(() => expect(screen.getByLabelText("Change goal")).toHaveValue("Final goal"));
    expect(screen.getByLabelText("Cultivating Change Talk score")).toHaveValue("2");
  });
});

describe("rating card: submit", () => {
  it("'Submit rating' sends final:true with the card and sets the gate flags", async () => {
    acceptFinal({ final: true, has_rating: true, no_rating: false, rating_id: "rating-final", updated_at: AT });
    const sid = newSession();
    await open(sid);
    setValue("Change goal", "Cut down");
    setValue("Empathy score", "5");
    await userEvent.click(screen.getByRole("button", { name: "Submit rating" }));
    expect(await screen.findByText(/Rating submitted/)).toBeInTheDocument();
    const last = puts.at(-1)!;
    expect(puts.map((put) => put.body.final)).toEqual([false, true]);
    expect(last.body.final).toBe(true);
    expect(last.body.no_rating).toBeUndefined();
    expect(last.body.card).toMatchObject({ change_goal: "Cut down", globals: { empathy: { score: 5 } } });
    const rating: Schemas["RatingView"] = { final: { rating_id: "rating-final", no_rating: false, card: last.body.card } };
    server.use(http.get(ratingUrl(), () => HttpResponse.json(rating)));
    act(() => statusSource.emit(sid, statusDoc({ uid: UID, rating_submitted: true, has_rating: true, updated_at: new Date().toISOString() })));
    await waitFor(() => expect(ratingStep()).toHaveAttribute("data-status", "done"));
  });

  it("locks the card after a successful submit: read-only fields, no more autosave, no 'Draft saved' (C11)", async () => {
    acceptFinal({ final: true, has_rating: true, no_rating: false, rating_id: "rating-final", updated_at: AT });
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"], shouldAdvanceTime: true });
    const sid = newSession();
    // Mounted alone: the status doc does not flip `readOnly`, as in the gap before it catches up.
    await renderPage(<RatingCard sessionId={sid} />, "/x", { user: USER });
    await screen.findByLabelText("Change goal");
    setValue("Change goal", "Cut down");
    setValue("Empathy score", "5");
    await userEvent.click(screen.getByRole("button", { name: "Submit rating" }));
    expect(await screen.findByText(/Rating submitted/)).toBeInTheDocument();
    expect(screen.getByLabelText("Change goal")).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Submit rating" })).not.toBeInTheDocument();
    expect(screen.queryByText("Draft saved")).not.toBeInTheDocument();
    expect(puts.map((put) => put.body.final)).toEqual([false, true]);
    const before = puts.length;
    fireEvent.blur(screen.getByLabelText("Change goal"));
    await vi.advanceTimersByTimeAsync(5000);
    await Promise.all(pending);
    expect(puts.slice(before)).toEqual([]);
    expect(screen.queryByText("Draft saved")).not.toBeInTheDocument();
    vi.useRealTimers();
  });

  it("'No rating' sends final:true and no_rating:true with only goal and span", async () => {
    acceptFinal({ final: true, has_rating: false, no_rating: true, rating_id: "rating-final", updated_at: AT });
    const sid = newSession();
    await open(sid);
    setValue("Change goal", "Cut down");
    setValue(/coded from/i, "00:10");
    setValue(/coded to/i, "00:50");
    setValue("Empathy score", "5");
    setValue("Additional notes / evaluation reasoning", "dropped");
    await userEvent.click(screen.getByRole("button", { name: /No rating/ }));
    expect(await screen.findByText(/without a rating/i)).toBeInTheDocument();
    const last = puts.at(-1)!;
    expect(puts.map((put) => put.body.final)).toEqual([false, true]);
    expect(last.body).toEqual({ final: true, no_rating: true, card: { change_goal: "Cut down", coded_span: { from_s: 10, to_s: 50 } } });
    const rating: Schemas["RatingView"] = { final: { rating_id: "rating-final", no_rating: true, card: last.body.card } };
    server.use(http.get(ratingUrl(), () => HttpResponse.json(rating)));
    act(() => statusSource.emit(sid, statusDoc({ uid: UID, rating_submitted: true, has_rating: false, updated_at: new Date().toISOString() })));
    await waitFor(() => expect(ratingStep()).toHaveAttribute("data-status", "done"));
  });

  it("blocks locally without a change goal and sends nothing", async () => {
    await open(newSession());
    await userEvent.click(screen.getByRole("button", { name: "Submit rating" }));
    expect(await screen.findByText(/change goal is required/i)).toBeInTheDocument();
    expect(puts.filter((p) => p.body.final)).toEqual([]);
  });

  it("maps the API's 422 rating_invalid to per-field messages", async () => {
    const error: Schemas["ErrorResponse"] = {
      status: 422, message: "Invalid rating", request_id: "rating-invalid",
      details: [
        { code: "rating_invalid", field: "notes", issue: "too_long", message: "Too long" },
        { code: "rating_invalid", field: "counts/gi/note", issue: "too_long", message: "Too long" },
      ],
    };
    server.use(
      http.put(ratingUrl(), () => HttpResponse.json(error, { status: 422 }), { once: true }),
      http.put(ratingUrl(), () => HttpResponse.json(error, { status: 422 }), { once: true }),
    );
    const sid = newSession();
    await open(sid);
    setValue("Change goal", "g");
    setValue("Additional notes / evaluation reasoning", "y".repeat(3001));
    setValue("Giving Information note", "z".repeat(1001));
    await userEvent.click(screen.getByRole("button", { name: "Submit rating" }));
    const notes = screen.getByLabelText("Additional notes / evaluation reasoning");
    await waitFor(() => expect(notes).toHaveAccessibleDescription(/3,000/));
    expect(screen.getByLabelText("Giving Information note")).toHaveAccessibleDescription(/1,000/);
    expect(screen.getByRole("alert")).toHaveTextContent(/needs a change/i);
    expect(ratingStep()).toHaveAttribute("data-status", "pending");
  });
});
