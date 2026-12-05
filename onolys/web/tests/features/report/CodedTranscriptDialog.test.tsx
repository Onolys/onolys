import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  drinkingSampleNotCoded,
  drinkingSampleReport,
  drinkingSampleTurns,
} from "@/features/report/sample";
import { ReportView, type TurnsState } from "@/features/report/ReportView";

const ready: TurnsState = { status: "ready", turns: drinkingSampleTurns };

function view(
  turns: TurnsState = ready,
  notCoded: ReadonlySet<string> | undefined = drinkingSampleNotCoded,
) {
  return render(
    <ReportView
      report={drinkingSampleReport}
      turns={turns}
      notCoded={notCoded}
    />,
  );
}

const dlg = () => screen.getByRole("dialog", { name: "Coded transcript" });
const isOpen = () => screen.queryByRole("dialog") !== null;

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("CodedTranscriptDialog", () => {
  it("is closed until opened, then opens as a modal with an accessible name", () => {
    view();
    expect(isOpen()).toBe(false);
    fireEvent.click(
      screen.getByRole("button", { name: "Open coded transcript" }),
    );
    expect(isOpen()).toBe(true);
    const d = dlg();
    expect(within(d).getByRole("heading", { name: "Coded transcript" })).toBeTruthy();
    expect(within(d).queryByText(/from the practitioner/)).toBeNull();
  });

  it("is 80vw wide on desktop with the shared dialog's sm width cap defeated, full-screen on mobile", () => {
    view();
    fireEvent.click(screen.getByRole("button", { name: "Open coded transcript" }));
    const d = dlg();
    expect(d).toHaveClass("w-[80vw]", "sm:max-w-none");
    expect(d).not.toHaveClass("sm:max-w-lg");
    expect(d).toHaveClass("max-[640px]:h-dvh", "max-[640px]:w-screen", "max-[640px]:rounded-none", "max-[640px]:border-0");
  });

  it("highlights a cited utterance for five seconds and clears it on close", () => {
    vi.useFakeTimers();
    view();
    fireEvent.click(screen.getAllByRole("link", { name: "Open utterance 31", hidden: true })[0]);
    const row = document.getElementById("utt-31")!;
    expect(row).toHaveClass("hl");
    act(() => vi.advanceTimersByTime(4900));
    expect(row).toHaveClass("hl");
    act(() => vi.advanceTimersByTime(100));
    expect(row).not.toHaveClass("hl");
    fireEvent.click(within(dlg()).getByRole("button", { name: "Close" }));
    fireEvent.click(screen.getAllByRole("link", { name: "Open utterance 31", hidden: true })[0]);
    expect(document.getElementById("utt-31")).toHaveClass("hl");
    fireEvent.click(within(dlg()).getByRole("button", { name: "Close" }));
    expect(document.getElementById("utt-31")).toBeNull();
  });

  it("closes on Escape and returns focus to the opener", async () => {
    view();
    const opener = screen.getByRole("button", {
      name: "Open coded transcript",
    });
    opener.focus();
    fireEvent.click(opener);
    expect(isOpen()).toBe(true);
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(isOpen()).toBe(false));
    await waitFor(() => expect(document.activeElement).toBe(opener));
  });

  it("returns focus to the Close-button path opener too", async () => {
    view();
    const opener = screen.getByRole("button", {
      name: "Open coded transcript",
    });
    opener.focus();
    fireEvent.click(opener);
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    await waitFor(() => expect(document.activeElement).toBe(opener));
  });

  it("renders the table with the five columns, row ids utt-N, and a legend from report codes", () => {
    view();
    fireEvent.click(
      screen.getByRole("button", { name: "Open coded transcript" }),
    );
    const heads = within(dlg())
      .getAllByRole("columnheader")
      .map((h) => h.textContent);
    expect(heads).toEqual(["Utt #", "Speaker", "Utterance", "Code(s)", "Why"]);
    expect(dlg().querySelector("#utt-1")).toBeTruthy();
    expect(dlg().querySelector("#utt-54")).toBeTruthy();
    const legend = dlg().querySelector("details[data-legend]")!;
    expect(legend.querySelector("summary")!.textContent).toBe("Code legend");
    expect(legend.textContent).toContain("Emphasize Autonomy");
    expect(legend.textContent).toContain("Persuade with Permission");
    expect(legend.textContent).toContain("Not coded");
  });

  it("shows both chips and both rationales on multi-code row 29", () => {
    view();
    fireEvent.click(
      screen.getByRole("button", { name: "Open coded transcript" }),
    );
    const row = dlg().querySelector("#utt-29")!;
    expect(
      [...row.querySelectorAll("[data-code]")].map((c) => c.textContent),
    ).toEqual(["EA", "PwP"]);
    expect(row.textContent).toContain("'your call'");
    expect(row.textContent).toContain(
      "Persuade with permission because client asked",
    );
  });

  it("shows 'Not coded' on turn 53 in sample mode and an em dash in real mode", () => {
    const { unmount } = view();
    fireEvent.click(
      screen.getByRole("button", { name: "Open coded transcript" }),
    );
    expect(dlg().querySelector("#utt-53")!.textContent).toContain("Not coded");
    unmount();
    view(ready, new Set());
    fireEvent.click(
      screen.getByRole("button", { name: "Open coded transcript" }),
    );
    const row = dlg().querySelector("#utt-53")!;
    expect(row.textContent).not.toContain("Not coded");
    expect(row.textContent).toContain("—");
  });

  it("client rows show no code and no dash", () => {
    view();
    fireEvent.click(
      screen.getByRole("button", { name: "Open coded transcript" }),
    );
    const cells = dlg().querySelectorAll("#utt-2 td");
    expect(cells[3].textContent).toBe("");
    expect(cells[4].textContent).toBe("");
  });

  it("has no inline style attributes (CSP)", () => {
    view();
    fireEvent.click(
      screen.getByRole("button", { name: "Open coded transcript" }),
    );
    expect(dlg().innerHTML).not.toMatch(/style="/);
  });

  it("on a transcript error shows the message with Try again, which calls retry", () => {
    const retry = vi.fn();
    view({ status: "error", retry });
    fireEvent.click(
      screen.getByRole("button", { name: "Open coded transcript" }),
    );
    const d = screen.getByRole("dialog", { name: "Coded transcript" });
    expect(
      within(d).getByText("We couldn't load the transcript."),
    ).toBeTruthy();
    fireEvent.click(within(d).getByRole("button", { name: "Try again" }));
    expect(retry).toHaveBeenCalledTimes(1);
    expect(d.querySelector("table")).toBeNull();
  });

  it("mounts a single dialog and shows no utterance links while the transcript errored", () => {
    view({ status: "error" });
    expect(screen.getByRole("button", { name: "Open coded transcript" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: /^Open utterance/ })).toBeNull();
  });

  it("lists chips and rationales in text order on the multi-code rows (mockup order)", () => {
    view();
    fireEvent.click(
      screen.getByRole("button", { name: "Open coded transcript" }),
    );
    const order: Record<number, string[]> = {
      29: ["EA", "PwP"],
      33: ["EA", "Q"],
      35: ["AF", "Q"],
      39: ["GI", "Q"],
      49: ["AF", "Seek"],
    };
    for (const [n, chips] of Object.entries(order)) {
      const row = dlg().querySelector(`#utt-${n}`)!;
      expect(
        [...row.querySelectorAll("[data-codes] [data-code]")].map((c) => c.textContent),
      ).toEqual(chips);
      const why = [...row.querySelectorAll("td:last-child .ui-cell > div")].map(
        (d) => d.textContent!.split(":")[0],
      );
      expect(why).toEqual(chips);
    }
  });
});

describe("CodedTranscriptDialog on narrow screens (C18)", () => {
  it("uses the shared stacking DataTable and labels every cell", () => {
    view();
    fireEvent.click(screen.getByRole("button", { name: "Open coded transcript" }));
    const d = dlg();
    expect(d.querySelector("table")!.className).toMatch(/ui-table /);
    const row = d.querySelector("#utt-25")!;
    const cells = [...row.querySelectorAll("td")];
    expect(cells.map((c) => c.getAttribute("data-label"))).toEqual(["Utt #", "Speaker", "Utterance", "Code(s)", "Why"]);
    expect(d.querySelector("[data-slot=table-container]")).toBeNull();
  });
});
