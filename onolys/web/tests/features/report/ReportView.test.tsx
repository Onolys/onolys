import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { drinkingSampleNotCoded, drinkingSampleReport, drinkingSampleTurns } from "@/features/report/sample";
import { formatDate } from "@ds";
import { ReportView } from "@/features/report/ReportView";

const ready = { status: "ready" as const, turns: drinkingSampleTurns };

const scroll = vi.fn();
beforeEach(() => {
  scroll.mockClear();
  Element.prototype.scrollIntoView = scroll as unknown as typeof Element.prototype.scrollIntoView;
});

function view(props: Partial<React.ComponentProps<typeof ReportView>> = {}) {
  return render(
    <ReportView
      report={drinkingSampleReport}
      turns={ready}
      title="Sample report"
      headerSlot={<p className="sub">Example report from a made-up role-play conversation.</p>}
      notCoded={drinkingSampleNotCoded}
      {...props}
    />,
  );
}

const dlg = () => screen.getByRole("dialog");

const rowOf = (name: string) => screen.getByRole("row", { name: new RegExp(`^${name}\\b`) });

describe("ReportView", () => {
  it("renders the sections in fixed order", () => {
    view();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Sample report");
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual([
      "At a glance",
      "Feedback: ideas to try",
      "Behaviour counts",
      "Coded transcript",
      "Notes",
    ]);
    expect(screen.getByText("Example report from a made-up role-play conversation.")).toBeTruthy();
  });

  it.each([
    { reportId: undefined, codedSpan: null, span: "Full conversation (54 utterances)" },
    { reportId: "report-id", codedSpan: null, span: "Full conversation (54 utterances)" },
    { reportId: "report-id", codedSpan: { start_ms: 5000, end_ms: 125000 }, span: "0:05 to 2:05" },
    { reportId: "report-id", codedSpan: { start_turn: 2, end_turn: 8 }, span: "Utterances 3 to 8" },
  ])("shows goal and one metadata line with $span (report ID: $reportId)", ({ reportId, codedSpan, span }) => {
    const report = structuredClone(drinkingSampleReport);
    report.header.coded_span = codedSpan;
    view({ report, reportId });
    const header = within(screen.getByRole("heading", { level: 1 }).closest("header")!);
    expect(header.getByText("Cut down on drinking")).toBeInTheDocument();
    expect(header.getAllByRole("listitem").map((item) => item.textContent)).toEqual([
      "Protocol MITI 4.2.1",
      `Coded span ${span}`,
      `Date ${formatDate("2026-11-20T09:30:00.000Z")}`,
    ]);
    expect(within(document.getElementById("notes")!).queryByText(/Coded span/)).toBeNull();
  });

  it("shows full conversation before the transcript loads", () => {
    view({ reportId: "report-id", turns: { status: "loading" } });
    expect(screen.getByText("Full conversation")).toBeInTheDocument();
  });

  it("shows how to copy a report ID manually when the clipboard rejects", async () => {
    const user = userEvent.setup();
    const clipboard = vi.spyOn(navigator.clipboard, "writeText").mockRejectedValue(new Error("private browser detail"));
    try {
      view({ reportId: "report-id" });
      await user.click(screen.getByText("Report details"));
      await user.click(screen.getByRole("button", { name: "Copy ID" }));
      expect(await screen.findByText("Could not copy. Select the text to copy it manually.")).toBeVisible();
    } finally {
      clipboard.mockRestore();
    }
  });

  it("shows the four globals with value and reason", () => {
    view();
    const items = screen.getAllByRole("listitem").filter((li) => li.hasAttribute("data-global"));
    expect(items).toHaveLength(4);
    expect(items.map((li) => within(li).getByRole("img").getAttribute("aria-label"))).toEqual([
      "2 out of 5",
      "2 out of 5",
      "2 out of 5",
      "3 out of 5",
    ]);
    expect(items[0].textContent).toContain("The client gives reasons to act");
  });

  it("renders all evidence inline as bracketed citations and opens the matching row", () => {
    view();
    const cct = screen.getAllByRole("listitem").filter((li) => li.hasAttribute("data-global"))[0];
    expect(cct.textContent).not.toContain("Evidence:");
    expect(within(cct).getAllByRole("link").map((b) => b.textContent)).toEqual(["[18]", "[19]", "[31]", "[40]", "[41]"]);
    fireEvent.click(within(cct).getByRole("link", { name: "Open utterance 31" }));
    expect(dlg()).toBeTruthy();
    expect(scroll.mock.instances[0]).toBe(document.getElementById("utt-31"));
  });

  it("links structured evidence by the current transcript order", () => {
    const r = structuredClone(drinkingSampleReport);
    r.globals[0].onolys.reason = "The response builds on change talk.";
    r.globals[0].onolys.evidence.push({
      ...r.globals[0].onolys.evidence[0], turn_id: "missing",
    });
    const turns = [...drinkingSampleTurns];
    [turns[17], turns[18]] = [turns[18], turns[17]];
    [turns[30], turns[31]] = [turns[31], turns[30]];
    view({ report: r, turns: { status: "ready", turns } });
    const cct = screen.getAllByRole("listitem").filter((li) => li.hasAttribute("data-global"))[0];
    expect(cct.textContent).toContain("The response builds on change talk.");
    expect(within(cct).getAllByRole("link").map((link) => link.textContent)).toEqual(
      ["[18]", "[19]", "[32]", "[40]", "[41]"],
    );
    fireEvent.click(within(cct).getByRole("link", { name: "Open utterance 32" }));
    expect(scroll.mock.instances[0]).toBe(document.getElementById("utt-32"));
  });

  it("keeps ordinary prose intact when arbitrary transcript IDs look like words or scores", () => {
    const r = structuredClone(drinkingSampleReport);
    r.globals![0].onolys.reason = "The client gives 3 reasons to act.";
    const turns = drinkingSampleTurns.map((t, i) => ({ ...t, id: i === 0 ? "The" : i === 1 ? "3" : t.id }));
    view({ report: r, turns: { status: "ready", turns } });
    const cct = screen.getAllByRole("listitem").filter((li) => li.hasAttribute("data-global"))[0];
    expect(cct.textContent).toContain("The client gives 3 reasons to act.");
  });

  it("uses a neutral code label when an older tip has no idea title", () => {
    const r = structuredClone(drinkingSampleReport);
    delete r.tips![0].title;
    view({ report: r });
    expect(screen.getByRole("heading", { name: "Confront: an idea to try" })).toBeInTheDocument();
  });

  it("uses the generated idea title and preserves the original observation verbatim", () => {
    const r = structuredClone(drinkingSampleReport);
    r.tips![0].title = "Reflect the client's aim first";
    r.tips![0].observation = "Onolys reads this as MI advice offered early.";
    view({ report: r });
    expect(screen.getByRole("heading", { name: "Reflect the client's aim first" })).toBeInTheDocument();
    expect(screen.getByText("Onolys reads this as MI advice offered early.")).toBeInTheDocument();
  });

  it("omits evidence links while the transcript is unavailable", () => {
    const { container } = view({ turns: { status: "loading" } });
    expect(container.querySelector("#glance button")).toBeNull();
  });

  it("renders the summary table with chips, and No reference level for null references", () => {
    view();
    const t = screen.getByRole("table", { name: "Summary scores" });
    const rows = within(t).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(6);
    const cells = rows.map((r) => within(r).getAllByRole("cell").map((c) => c.textContent));
    expect(cells[0].slice(1)).toEqual(["2.0", "3.0", "4.0", "Below fair"]);
    expect(cells[1].slice(1)).toEqual(["2.5", "3.5", "4.0", "Below fair"]);
    expect(cells[2].slice(1)).toEqual(["58%", "40%", "50%", "Good"]);
    expect(cells[3].slice(1)).toEqual(["1.7", "1.0", "2.0", "Fair"]);
    expect(cells[4].slice(1)).toEqual(["6", "–", "–", "No reference level"]);
    expect(cells[5].slice(1)).toEqual(["2", "–", "–", "No reference level"]);
    expect(within(rows[4]).queryByText(/Fair|Good|Below/)).toBeNull();
    expect(screen.getByText("Fair and good are reference levels, not pass marks.")).toBeTruthy();
  });

  it("renders ranked tip cards with quote, utterance link, alternative and why", () => {
    view();
    const tips = screen.getAllByRole("listitem").filter((li) => li.hasAttribute("data-tip"));
    expect(tips).toHaveLength(3);
    expect(within(tips[0]).getByRole("heading", { level: 3 })).toBeInTheDocument();
    expect(tips[0].textContent).toContain("Arguing against cutting down closed the client off");
    expect(within(tips[0]).getByText("Confront")).toBeTruthy();
    expect(within(tips[0]).getByText("What was said")).toBeTruthy();
    expect(within(tips[0]).getByText("Try instead")).toBeTruthy();
    expect(within(tips[0]).getByText("Why it matters")).toBeTruthy();
    expect(tips[0].querySelector("[data-try] [data-eg]")!.textContent).toContain("You'd like to keep wine in your life");
    fireEvent.click(within(tips[0]).getByRole("link", { name: "Open utterance 25" }));
    expect(dlg()).toBeTruthy();
    expect(scroll.mock.instances[0]).toBe(document.getElementById("utt-25"));
  });

  it("hides Feedback when there are no tips and never shows warnings there", () => {
    const none = { ...drinkingSampleReport, tips: [], warnings: [{ code: "tips_failed" }] };
    view({ report: none });
    expect(screen.queryByRole("heading", { name: /Feedback/ })).toBeNull();
    expect(screen.getByRole("heading", { name: "Notes" })).toBeTruthy();
  });

  it("shows no warning text inside Feedback", () => {
    view({ report: { ...drinkingSampleReport, warnings: [{ code: "tips_failed" }, { code: "short_session" }] } });
    const fb = document.getElementById("feedback")!;
    expect(fb.textContent).not.toMatch(/couldn't write tips|shorter than 10 minutes/);
  });

  it("totals are round(sum of unrounded means), not the sum of rounded rows", () => {
    const r = structuredClone(drinkingSampleReport);
    const mean = (id: string, v: number) => {
      r.behaviours!.find((b) => b.item_id === id)!.onolys_count.mean = v;
    };
    mean("affirm", 1.5);
    mean("seek_collab", 1.5);
    mean("emphasize_autonomy", 0);
    view({ report: r });
    const t = screen.getByRole("table", { name: "Behaviour counts" });
    const cellOf = (label: string) => {
      const row = within(t).getAllByRole("row").find((tr) => within(tr).queryAllByRole("cell")[1]?.textContent === label)!;
      return within(row).getAllByRole("cell").at(-1)!.textContent;
    };
    expect(cellOf("Affirm")).toBe("2");
    expect(cellOf("Seek Collaboration")).toBe("2");
    expect(cellOf("Emphasize Autonomy")).toBe("0");
    expect(cellOf("Total MI-adherent")).toBe("3");
  });

  it("builds the coded rows once: the section count and the dialog count agree", () => {
    view();
    fireEvent.click(screen.getByRole("button", { name: "Open coded transcript" }));
    expect(within(dlg()).getByText(/54 utterances, 27 from the practitioner/)).toBeTruthy();
    expect(screen.getAllByRole("dialog")).toHaveLength(1);
  });

  it("associates behaviour values with both their column and group headers", () => {
    view();
    const counts = within(screen.getByRole("table", { name: "Behaviour counts" }));
    const countHeader = counts.getByRole("columnheader", { name: "Count" });
    const group = counts.getByRole("rowheader", { name: "Information & persuasion" });
    const row = counts.getByRole("row", { name: /Giving Information/ });
    const count = within(row).getAllByRole("cell").at(-1);
    expect(group).toHaveAttribute("scope", "rowgroup");
    expect(count).toHaveAttribute("headers", `${countHeader.id} ${group.id}`);
    expect(row.closest("tbody")).toBe(group.closest("tbody"));
  });

  it("shows counts and totals from the sample, rounding the mean", () => {
    const r = structuredClone(drinkingSampleReport);
    r.behaviours!.find((b) => b.item_id === "gi")!.onolys_count.mean = 1.6;
    view({ report: r });
    const t = screen.getByRole("table", { name: "Behaviour counts" });
    const count = (label: string) => {
      const row = within(t).getAllByRole("row").find((tr) => within(tr).queryAllByRole("cell")[1]?.textContent === label)!;
      return within(row).getAllByRole("cell").at(-1)!.textContent;
    };
    expect(count("Giving Information")).toBe("2");
    expect(count("Persuade")).toBe("1");
    expect(count("Persuade with Permission")).toBe("3");
    expect(count("Question")).toBe("7");
    expect(count("Simple Reflection")).toBe("5");
    expect(count("Complex Reflection")).toBe("7");
    expect(count("Affirm")).toBe("2");
    expect(count("Seek Collaboration")).toBe("2");
    expect(count("Emphasize Autonomy")).toBe("2");
    expect(count("Confront")).toBe("1");
    expect(count("Total MI-adherent")).toBe("6");
    expect(count("Total MI non-adherent (Confront + Persuade)")).toBe("2");
    expect(rowOf("Information & persuasion")).toBeTruthy();
  });

  it("shows the transcript count line and button; disabled while loading", () => {
    const { unmount } = view();
    const line = "54 utterances, 27 from the practitioner. Each code shows the reason it was given.";
    expect(screen.getAllByText(line)).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Open coded transcript" }));
    expect(dlg()).toBeTruthy();
    expect(screen.getAllByText(line, { exact: true })).toHaveLength(2);
    expect(scroll).not.toHaveBeenCalled();
    unmount();
    view({ turns: { status: "loading" } });
    const b = screen.getByRole("button", { name: "Loading transcript…" }) as HTMLButtonElement;
    expect(b.disabled).toBe(true);
  });

  it("shows a transcript error with Try again when a retry is given", () => {
    const retry = vi.fn();
    view({ turns: { status: "error", retry } });
    expect(screen.getAllByText("We couldn't load the transcript.")).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(retry).toHaveBeenCalled();
  });

  it("renders Notes last with the engine statement, limits and the short_session warning once", () => {
    view();
    const heads = screen.getAllByRole("heading", { level: 2 });
    expect(heads.at(-1)!.textContent).toBe("Notes");
    const items = within(document.getElementById("notes")!).getAllByRole("listitem").map((li) => li.textContent);
    const m = drinkingSampleReport.method!;
    expect(items).toEqual([
      m.statement,
      ...m.limits,
      "This session is shorter than 10 minutes, so global ratings may be harder to judge.",
    ]);
    expect(screen.queryByText(/Method\s*&\s*limits/)).toBeNull();
    const notes = within(document.getElementById("notes")!);
    expect(notes.queryByText(/Moyers|Manuel|Ernst|citation|not official|not an official/i)).toBeNull();
    expect(notes.queryByRole("link", { name: /Coding Manual/ })).toBeNull();
  });

  it("discloses unplaced coded instances in Notes while preserving the behaviour count", () => {
    const report = structuredClone(drinkingSampleReport);
    const question = report.behaviours!.find((b) => b.item_id === "question")!;
    question.instances![0].turn_id = "missing";
    question.instances![1].end = 1_000_000;
    view({ report });

    const notes = within(document.getElementById("notes")!);
    expect(notes.getByText("2 coded instances could not be placed in the transcript.")).toBeInTheDocument();
    const counts = within(screen.getByRole("table", { name: "Behaviour counts" }));
    expect(counts.getByRole("row", { name: /Question 7$/ })).toBeInTheDocument();
  });

  it.each([
    ["unknown_speaker", "Some utterances had an unknown speaker and were treated as coming from someone other than the practitioner."],
    ["language_not_validated", "This coding system has not been validated for the session's language. Interpret the results with care."],
  ])("shows a specific caveat for %s once without exposing warning details", (code, note) => {
    const warning = { code, detail: "Private warning detail", item_id: "Private identifier" };
    view({ report: { ...drinkingSampleReport, warnings: [warning, { code }] } });
    const notes = within(document.getElementById("notes")!);
    expect(notes.getAllByText(note)).toHaveLength(1);
    expect(notes.queryByText(/Private|processing note/)).toBeNull();
  });

  it("shows one affected-turn count for the unknown-speaker caveat", () => {
    view({ report: { ...drinkingSampleReport, warnings: [
      { code: "unknown_speaker" },
      { code: "unknown_speaker", affected_turn_count: 3 },
    ] } });
    const notes = within(document.getElementById("notes")!);
    expect(notes.getAllByText(/unknown speaker/)).toHaveLength(1);
    expect(notes.getByText(/3 utterances affected/)).toBeInTheDocument();
  });

  it("dedupes warnings and shows unknown codes as one generic line", () => {
    const r = { ...drinkingSampleReport, warnings: [{ code: "overlap" }, { code: "overlap" }, { code: "new_a" }, { code: "new_b" }] };
    view({ report: r });
    const items = within(document.getElementById("notes")!).getAllByRole("listitem").map((li) => li.textContent);
    expect(items.filter((t) => t === "Some coded lines overlapped, so only one code was kept for them.")).toHaveLength(1);
    expect(items.filter((t) => t === "Some parts of this report had a processing note.")).toHaveLength(1);
  });

  it("emits no inline style attribute", () => {
    const { container } = view();
    expect(container.innerHTML).not.toMatch(/style=/);
  });
});

describe("ReportView follow-ups (C14, C15, warnings)", () => {
  it("formats the header date with the shared formatter (user's locale and zone)", async () => {
    view();
    expect(screen.getByText(formatDate("2026-11-20T09:30:00.000Z"))).toBeTruthy();
    expect(screen.queryByText("20 Nov 2026")).toBeNull();
  });

  it("shows a dash labelled 'no data' (not 0) when a behaviour has no onolys_count, and no total from nothing", () => {
    const r = structuredClone(drinkingSampleReport);
    delete (r.behaviours!.find((b) => b.item_id === "confront") as { onolys_count?: unknown }).onolys_count;
    view({ report: r });
    const t = screen.getByRole("table", { name: "Behaviour counts" });
    const row = within(t).getAllByRole("row").find((tr) => within(tr).queryAllByRole("cell")[1]?.textContent === "Confront")!;
    const cell = within(row).getAllByRole("cell").at(-1)!;
    expect(cell.textContent).toBe("–");
    expect(within(cell).getByRole("img", { name: "no data" })).toBeTruthy();
  });
});
