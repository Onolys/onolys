import { server } from "tests/helpers/server";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { me, respond, usage } from "tests/helpers/api";
import { here, signInTestUser, testService } from "tests/helpers/renderApp";
import { renderPage } from "tests/helpers/renderPage";
import { CONTACT_EMAIL } from "@/config";
import { NewSessionChooser } from "@/features/dashboard/NewSessionChooser";

const USER = { email: "rater@clinic.org", verified: true };
const render = () => renderPage(<NewSessionChooser />, "/new", { user: USER });
const main = () => within(screen.getByRole("main"));

describe("new session chooser", () => {
  it("has the Welcome h1, no Sessions heading, and both cards", async () => {
    server.use(respond.usage(usage({ eval: { month: { used: 0, cap: 20, resets_at: "2026-01-01T00:00:00.000Z" } } })));
    const { queryClient } = await render();
    expect(await screen.findByRole("heading", { level: 1, name: "Welcome rater" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { level: 1, name: "Sessions" })).toBeNull();
    expect(main().getByRole("heading", { level: 2, name: "Practise with an AI client" })).toBeInTheDocument();
    expect(main().getByRole("heading", { level: 2, name: "Code a recording" })).toBeInTheDocument();
    expect(main().getByRole("link", { name: "Start AI Interview" })).toHaveAttribute("href", "/interviews/new");
    await waitFor(() => expect(queryClient.isFetching()).toBe(0));
  });

  it("greets by Firebase displayName (trimmed) when set", async () => {
    server.use(respond.usage(usage({ eval: { month: { used: 0, cap: 20, resets_at: "2026-01-01T00:00:00.000Z" } } })));
    const { queryClient } = await renderPage(<NewSessionChooser />, "/new", { user: { ...USER, displayName: "  Dana Lee " } });
    expect(await screen.findByRole("heading", { level: 1, name: "Welcome Dana Lee" })).toBeInTheDocument();
    await waitFor(() => expect(queryClient.isFetching()).toBe(0));
  });

  it("falls back to the email local part when displayName is blank", async () => {
    server.use(respond.usage(usage({ eval: { month: { used: 0, cap: 20, resets_at: "2026-01-01T00:00:00.000Z" } } })));
    const { queryClient } = await renderPage(<NewSessionChooser />, "/new", { user: { ...USER, displayName: "   " } });
    expect(await screen.findByRole("heading", { level: 1, name: "Welcome rater" })).toBeInTheDocument();
    await waitFor(() => expect(queryClient.isFetching()).toBe(0));
  });

  it("is just Welcome when there is neither name nor email", async () => {
    server.use(respond.usage(usage({ eval: { month: { used: 0, cap: 20, resets_at: "2026-01-01T00:00:00.000Z" } } })));
    const service = testService();
    await signInTestUser(service, USER);
    const onAuthStateChanged = service.onAuthStateChanged.bind(service);
    service.onAuthStateChanged = (cb) => onAuthStateChanged((u) => cb(u && { ...u, email: null })); // an account without an address
    const { queryClient } = await renderPage(<NewSessionChooser />, "/new", { service });
    expect(await screen.findByRole("heading", { level: 1, name: "Welcome" })).toBeInTheDocument();
    await waitFor(() => expect(queryClient.isFetching()).toBe(0));
  });

  it("shows the usage lines and a New session link", async () => {
    server.use(respond.usage(usage({ eval: { month: { used: 0, cap: 20, resets_at: "2026-01-01T00:00:00.000Z" } } })));
    const { router, queryClient } = await render();
    expect(await main().findByRole("group", { name: "20 of 20 left this month" })).toHaveTextContent("20/20");
    expect(main().getByRole("group", { name: "5 of 5 left this month" })).toHaveTextContent("5/5");
    expect(main().queryAllByRole("meter")).toHaveLength(0);
    const link = main().getByRole("link", { name: "New session" });
    expect(link).toHaveAttribute("href", "/sessions/new");
    await userEvent.click(link);
    expect(here(router)).toBe("/sessions/new");
    await waitFor(() => expect(queryClient.isFetching()).toBe(0));
  });

  it("at the eval cap, disables New session until usage refreshes", async () => {
    server.use(respond.usage(usage({ eval: { month: { used: 0, cap: 0, resets_at: "2026-01-01T00:00:00.000Z" } } })));
    const { queryClient } = await render();
    const count = await main().findByRole("group", { name: "0 of 0 left this month" });
    expect(count).toHaveTextContent("0/0");
    expect(count.querySelector(".text-destructive")).not.toBeNull();
    expect(main().getByRole("button", { name: "New session" })).toBeDisabled();
    expect(main().queryByRole("link", { name: "New session" })).not.toBeInTheDocument();
    expect(main().getByText(/reached this month's limit/i)).toHaveTextContent(/resets on .+2026/);
    server.use(respond.usage(usage()));
    void queryClient.invalidateQueries({ queryKey: ["usage"] });
    expect(await main().findByRole("link", { name: "New session" })).toHaveAttribute("href", "/sessions/new");
    await waitFor(() => expect(queryClient.isFetching()).toBe(0));
  });

  it("over the interview cap: disables Start AI Interview and explains", async () => {
    server.use(respond.usage(usage({
      eval: { month: { used: 0, cap: 20, resets_at: "2026-01-01T00:00:00.000Z" } },
      interview: { month: { used: 0, cap: 0, resets_at: "2026-01-01T00:00:00.000Z" } },
    })));
    const { router, queryClient } = await render();
    const btn = await main().findByRole("button", { name: "Start AI Interview" });
    expect(btn).toBeDisabled();
    expect(main().queryByRole("link", { name: "Start AI Interview" })).toBeNull();
    expect(main().getByText(/limit|reached/i)).toBeInTheDocument();
    expect(here(router)).toBe("/new");
    await waitFor(() => expect(queryClient.isFetching()).toBe(0));
  });
  it("shows the AI interview card with its data-track attributes when ai_interview is on", async () => {
    server.use(respond.me(me({ ai_interview: true })), respond.usage(usage()));
    const { queryClient } = await render();
    expect(await main().findByRole("heading", { level: 2, name: "Practise with an AI client" })).toBeInTheDocument();
    expect(main().getByRole("link", { name: "Start AI Interview" })).toHaveAttribute("data-track", "start_interview");
    expect(main().getByRole("link", { name: "New session" })).toHaveAttribute("data-track", "new_session");
    await waitFor(() => expect(queryClient.isFetching()).toBe(0));
  });

  it("hides the whole AI interview card when ai_interview is off, keeping the upload card", async () => {
    server.use(respond.me(me({ ai_interview: false })), respond.usage(usage()));
    const { queryClient } = await render();
    await waitFor(() => expect(main().queryByRole("heading", { level: 2, name: "Practise with an AI client" })).toBeNull());
    await waitFor(() => expect(queryClient.isFetching()).toBe(0));
    expect(main().queryByText(/Start AI Interview/)).toBeNull();
    expect(main().queryByRole("group", { name: "5 of 5 left this month" })).toBeNull();
    expect(main().getByRole("heading", { level: 2, name: "Code a recording" })).toBeInTheDocument();
    expect(main().getByRole("link", { name: "New session" })).toHaveAttribute("data-track", "new_session");
  });
  it("hides the Code a recording card when coding_miti is off, keeping the AI card", async () => {
    server.use(respond.me(me({ coding_miti: false })), respond.usage(usage()));
    const { queryClient } = await render();
    expect(await main().findByRole("heading", { level: 2, name: "Practise with an AI client" })).toBeInTheDocument();
    expect(main().queryByRole("heading", { level: 2, name: "Code a recording" })).toBeNull();
    expect(main().queryByRole("link", { name: "New session" })).toBeNull();
    expect(main().queryByText("No session types available.")).toBeNull();
    await waitFor(() => expect(queryClient.isFetching()).toBe(0));
  });

  it("shows one contact note and no cards when ai_interview and coding_miti are both off", async () => {
    server.use(respond.me(me({ ai_interview: false, coding_miti: false })), respond.usage(usage()));
    const { queryClient } = await render();
    const note = await main().findByText(/No session types available\./);
    expect(note).toHaveTextContent("No session types available. Contact us.");
    expect(main().getByRole("link", { name: "Contact us." })).toHaveAttribute("href", `mailto:${CONTACT_EMAIL}`);
    expect(main().queryAllByRole("heading", { level: 2 })).toHaveLength(0);
    await waitFor(() => expect(queryClient.isFetching()).toBe(0));
  });

  it("shows both cards and no note when both flags are on", async () => {
    server.use(respond.me(me({ ai_interview: true, coding_miti: true })), respond.usage(usage()));
    const { queryClient } = await render();
    expect(await main().findByRole("heading", { level: 2, name: "Code a recording" })).toBeInTheDocument();
    expect(main().getByRole("heading", { level: 2, name: "Practise with an AI client" })).toBeInTheDocument();
    expect(main().queryByText(/No session types available/)).toBeNull();
    await waitFor(() => expect(queryClient.isFetching()).toBe(0));
  });
});
