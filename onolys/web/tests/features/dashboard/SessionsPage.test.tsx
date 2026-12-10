import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it } from "vitest";
import { apiBaseUrl } from "@/api/client";
import type { components } from "@/api/schema";
import { server } from "tests/helpers/server";
import { here } from "tests/helpers/renderApp";
import { renderPage } from "tests/helpers/renderPage";
import { me, respond } from "tests/helpers/api";
import { DASHBOARD_POLL_MS } from "@/constants";
import { sessionsRefetchInterval } from "@/features/dashboard/chips";
import { SessionsPage } from "@/features/dashboard/SessionsPage";

const render = async (opts: Parameters<typeof renderPage>[2]) => {
  const rendered = await renderPage(<SessionsPage />, "/sessions", opts);
  await waitFor(() => expect(rendered.queryClient.isFetching()).toBe(0));
  return rendered;
};
const listUrl = `${apiBaseUrl()}/sessions`;
type Schemas = components["schemas"];
const listResponse = (body: Schemas["SessionList"]) => HttpResponse.json(body);
beforeEach(() => server.use(http.get(listUrl, () => listResponse({ items: [] }))));
const USER = { email: "rater@clinic.org", verified: true };

const main = () => within(screen.getByRole("main"));
const rowOf = (name: RegExp | string) => main().getByRole("link", { name }).closest("li") as HTMLElement;

const item = (id: string, status: Schemas["SessionListItem"]["status"], extra: Partial<Schemas["SessionListItem"]> = {}): Schemas["SessionListItem"] => ({
  id,
  title: `Session ${id}`,
  status,
  created_at: "2026-11-18T10:00:00.000Z",
  latest_report_version: null,
  error_code: null,
  ...extra,
});

describe("sessions page: list", () => {
  it("still shows the AI interview badge on past interviews when ai_interview is off", async () => {
    server.use(
      respond.me(me({ ai_interview: false })),
      http.get(listUrl, () => listResponse({ items: [item("iv1", "report_ready", { latest_report_version: 1, interview_id: "i1" }), item("up1", "running")] })),
    );
    await render({ user: USER });
    expect(within(await waitFor(() => rowOf("Session iv1"))).getByText("AI interview")).toBeInTheDocument();
    expect(within(rowOf("Session up1")).queryByText("AI interview")).toBeNull();
  });

  it("shows a status chip for every state, each row linking to the session", async () => {
    const cases: [Schemas["SessionListItem"]["status"], string][] = [
      ["created", "Uploading"],
      ["uploading", "Uploading"],
      ["upload_incomplete", "Upload incomplete"],
      ["validating", "Checking audio"],
      ["transcribing", "Transcribing"],
      ["detecting", "Identifying clinician"],
      ["running", "Coding"],
      ["report_ready", "Report ready"],
      ["failed", "Failed"],
      ["deleting", "Deleting"],
    ];
    server.use(
      http.get(listUrl, () =>
        listResponse({ items: cases.map(([s], i) => item(`s${i}`, s, s === "report_ready" ? { latest_report_version: 2 } : {})) }),
      ),
    );
    await render({ user: USER });
    for (const [i, [, label]] of cases.entries()) {
      const li = await waitFor(() => rowOf(`Session s${i}`));
      expect(within(li).getByText(label)).toBeInTheDocument();
      expect(within(li).getByRole("link", { name: `Session s${i}` })).toHaveAttribute("href", i === 7 ? `/sessions/s${i}/reports/2` : `/sessions/s${i}`);
    }
  });

  it("links completed titles straight to the report with one link per row", async () => {
    server.use(
      http.get(listUrl, () =>
        listResponse({
          items: [
            item("run1", "running"),
            item("bad1", "failed", { error_code: "internal_error" }),
            item("ok1", "report_ready", { latest_report_version: 3 }),
          ],
        }),
      ),
    );
    const user = userEvent.setup();
    const { router } = await render({ user: USER });
    expect(await main().findByRole("link", { name: "Session run1" })).toHaveAttribute("href", "/sessions/run1");
    expect(main().getByRole("link", { name: "Session bad1" })).toHaveAttribute("href", "/sessions/bad1");
    expect(within(rowOf("Session run1")).queryByRole("link", { name: /Report v/ })).toBeNull();
    expect(main().getByRole("link", { name: "Session ok1" })).toHaveAttribute("href", "/sessions/ok1/reports/3");
    const completedRow = rowOf("Session ok1");
    expect(within(completedRow).getAllByRole("link")).toHaveLength(1);
    expect(within(completedRow).queryByRole("link", { name: /Report v/ })).toBeNull();
    expect(completedRow.lastElementChild?.tagName).toBe("TIME");
    expect(completedRow.lastElementChild).toHaveAttribute("dateTime", "2026-11-18T10:00:00.000Z");
    const rep = within(completedRow).getByRole("link", { name: "Session ok1" });
    await user.click(rep);
    expect(here(router)).toBe("/sessions/ok1/reports/3");
  });

  it("uses the date when a session has no title", async () => {
    server.use(http.get(listUrl, () => listResponse({ items: [item("x1", "failed", { title: null })] })));
    await render({ user: USER });
    const link = await main().findByRole("link", { name: /Nov 18, 2026/ });
    expect(link).toHaveAttribute("href", "/sessions/x1");
  });

  it("pages with Load more until next_cursor runs out", async () => {
    const user = userEvent.setup();
    const entries = Array.from({ length: 23 }, (_, index) => {
      const title = `S${String(23 - index).padStart(2, "0")}`;
      return item(title, "created", { title });
    });
    const calls: string[] = [];
    server.use(
      http.get(listUrl, ({ request }) => {
        calls.push(new URL(request.url).search);
        return listResponse({ items: entries.slice(0, 20), next_cursor: "20" });
      }, { once: true }),
      http.get(listUrl, ({ request }) => {
        calls.push(new URL(request.url).search);
        return listResponse({ items: entries.slice(20), next_cursor: null });
      }),
    );
    await render({ user: USER });
    await main().findByRole("link", { name: "S23" });
    expect(main().getAllByRole("listitem")).toHaveLength(20);
    expect(main().queryByRole("link", { name: "S03" })).toBeNull();
    await user.click(main().getByRole("button", { name: "Load more" }));
    await main().findByRole("link", { name: "S01" });
    expect(main().getAllByRole("listitem")).toHaveLength(23);
    expect(main().queryByRole("button", { name: "Load more" })).toBeNull();
    expect(calls[1]).toContain("cursor=20");
  });

  it("keeps a request error local with a working Try again", async () => {
    server.use(
      http.get(listUrl, () => HttpResponse.json(
        { schema_version: "0.0.1", status: 400, message: "x", details: [{ code: "invalid_parameters", message: "x" }], request_id: "r" } satisfies Schemas["ErrorResponse"],
        { status: 400 },
      ), { once: true }),
      http.get(listUrl, () => listResponse({ items: [item("z", "running")] })),
    );
    const user = userEvent.setup();
    await render({ user: USER });
    const btn = await main().findByRole("button", { name: "Try again" });
    await user.click(btn);
    expect(await main().findByRole("link", { name: "Session z" })).toBeInTheDocument();
  });
});

describe("sessions page: heading", () => {
  it("has the Sessions h1 and no landing cards", async () => {
    await render({ user: USER });
    expect(await screen.findByRole("heading", { level: 1, name: "Sessions" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { level: 2 })).toBeNull();
  });
});

describe("sessions page: empty state", () => {
  it("explains Onolys in one line and links to /new, with no sample link", async () => {
    const user = userEvent.setup();
    const { router } = await render({ user: USER });
    expect(await main().findByText(/Onolys .*MITI/i)).toBeInTheDocument();
    expect(main().getByText(/evidence from your transcript and tips to improve/i)).toBeInTheDocument();
    expect(main().queryByText(/your own rating/i)).toBeNull();
    expect(main().queryByRole("link", { name: /sample/i })).toBeNull();
    const link = main().getByRole("link", { name: "Start a new session" });
    expect(link).toHaveAttribute("href", "/new");
    await user.click(link);
    expect(here(router)).toBe("/new");
  });
});

describe("sessions page: freshness", () => {
  it("polls every 10 s only while a session is in progress", () => {
    expect(sessionsRefetchInterval([{ status: "report_ready" }, { status: "running" }])).toBe(DASHBOARD_POLL_MS);
    expect(DASHBOARD_POLL_MS).toBe(10_000);
    expect(sessionsRefetchInterval([{ status: "report_ready" }, { status: "failed" }, { status: "upload_incomplete" }])).toBe(false);
    expect(sessionsRefetchInterval([{ status: "detecting" }])).toBe(DASHBOARD_POLL_MS);
    expect(sessionsRefetchInterval(undefined)).toBe(false);
  });

  it("keeps the loaded list and shows an inline error when Load more fails", async () => {
    server.use(
      http.get(listUrl, () => listResponse({ items: [item("a1", "report_ready")], next_cursor: "c2" }), { once: true }),
      http.get(listUrl, () => HttpResponse.json({ status: 500, message: "x", details: [{ code: "internal_error", message: "x" }] } satisfies Schemas["ErrorResponse"], { status: 500 })),
    );
    await render({ user: USER });
    await userEvent.click(await screen.findByRole("button", { name: "Load more" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(main().getByRole("link", { name: "Session a1" })).toBeInTheDocument();
  });
});

describe("sessions page: unknown status (C17)", () => {
  it("renders a neutral chip instead of crashing the dashboard", async () => {
    // Deliberately outside the generated enum: a future server state must still render safely.
    server.use(http.get(listUrl, () => HttpResponse.json({ items: [{ ...item("s0", "created"), status: "brand_new_state" }, item("s1", "report_ready", { latest_report_version: 1 })] })));
    await render({ user: USER });
    const li = await waitFor(() => rowOf("Session s0"));
    expect(within(li).getByText("Status unavailable")).toBeInTheDocument();
    expect(within(rowOf("Session s1")).getByText("Report ready")).toBeInTheDocument();
  });
});
