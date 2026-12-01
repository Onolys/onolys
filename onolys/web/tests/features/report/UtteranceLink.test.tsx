import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  drinkingSampleNotCoded,
  drinkingSampleReport,
  drinkingSampleTurns,
} from "@/features/report/sample";
import { ReportView } from "@/features/report/ReportView";
import { UtteranceLink } from "@/features/report/UtteranceLink";

function view() {
  return render(
    <ReportView
      report={drinkingSampleReport}
      turns={{ status: "ready", turns: drinkingSampleTurns }}
      notCoded={drinkingSampleNotCoded}
    />,
  );
}

/** First link for utterance n (links repeat across globals and tips). */
const link = (n: number) =>
  screen.getAllByRole("link", { name: `Open utterance ${n}`, hidden: true })[0];

const row = (n: number) => document.getElementById(`utt-${n}`) as HTMLElement;
let scroll: ReturnType<typeof vi.fn>;

beforeEach(() => {
  scroll = vi.fn();
  Element.prototype.scrollIntoView =
    scroll as unknown as typeof Element.prototype.scrollIntoView;
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const reduced = (on: boolean) =>
  vi.stubGlobal("matchMedia", (q: string) => ({
    matches: on && q.includes("reduce"),
    media: q,
    addEventListener() {},
    removeEventListener() {},
  }));

describe("UtteranceLink", () => {
  it("surfaces a missing coded transcript provider", () => {
    expect(() => render(<UtteranceLink n={25} />)).toThrow("Coded transcript dialog is unavailable.");
  });

  it("is a citation link labelled with the number and an accessible name", () => {
    view();
    const b = link(25);
    expect(b.textContent).toBe("[25]");
  });

  it("opens the dialog and scrolls row 25 to the centre (smooth by default)", () => {
    reduced(false);
    view();
    fireEvent.click(link(25));
    expect(screen.getByRole("dialog")).toBeTruthy();
    expect(scroll).toHaveBeenCalledTimes(1);
    expect(scroll.mock.instances[0]).toBe(row(25));
    expect(scroll).toHaveBeenCalledWith({
      block: "center",
      behavior: "smooth",
    });
  });

  it("highlights the row for about 5 s then removes the class", () => {
    vi.useFakeTimers();
    view();
    fireEvent.click(link(25));
    expect(row(25).classList.contains("hl")).toBe(true);
    vi.advanceTimersByTime(4900);
    expect(row(25).classList.contains("hl")).toBe(true);
    vi.advanceTimersByTime(200);
    expect(row(25).classList.contains("hl")).toBe(false);
  });

  it("moves the highlight when another link is used", () => {
    vi.useFakeTimers();
    view();
    fireEvent.click(link(25));
    fireEvent.click(link(31));
    expect(row(25).classList.contains("hl")).toBe(false);
    expect(row(31).classList.contains("hl")).toBe(true);
    expect(scroll).toHaveBeenCalledTimes(2);
  });

  it("with reduced motion scrolls instantly and still marks the row (static outline via CSS)", () => {
    reduced(true);
    view();
    fireEvent.click(link(25));
    expect(scroll).toHaveBeenCalledWith({ block: "center", behavior: "auto" });
    expect(row(25).classList.contains("hl")).toBe(true);
  });
});
