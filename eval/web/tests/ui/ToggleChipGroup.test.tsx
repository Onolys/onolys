// @vitest-environment jsdom
import { useState } from "react";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ToggleChipGroup } from "@/ui/ToggleChipGroup";

afterEach(cleanup);

describe("ToggleChipGroup", () => {
  it("labels its group, exposes toggle state, slots children and disables individual chips", () => {
    const change = vi.fn();
    function Picker() {
      const [selected, setSelected] = useState(["a"]);
      return <ToggleChipGroup label="Combinations" value={selected} onValueChange={next => { setSelected(next); change(next); }} items={[
        { value: "a", children: <span>Combo A</span> },
        { value: "b", children: "Combo B" },
        { value: "c", children: "Failed combo", disabled: true },
      ]} />;
    }
    render(<Picker />);
    const group = screen.getByRole("group", { name: "Combinations" });
    const a = within(group).getByRole("button", { name: "Combo A" });
    expect(a.getAttribute("aria-pressed")).toBe("true");
    const b = within(group).getByRole("button", { name: "Combo B" });
    expect(b.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(b);
    expect(b.getAttribute("aria-pressed")).toBe("true");
    expect(change).toHaveBeenLastCalledWith(["a", "b"]);
    fireEvent.click(a);
    expect(a.getAttribute("aria-pressed")).toBe("false");
    expect(change).toHaveBeenLastCalledWith(["b"]);
    const disabled = within(group).getByRole("button", { name: "Failed combo" });
    expect((disabled as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(disabled);
    expect(change).toHaveBeenCalledTimes(2);
  });
});

describe("ToggleChipGroup single", () => {
  it("selects exactly the clicked chip", () => {
    const change = vi.fn();
    render(<ToggleChipGroup single label="Axis" value={["turns"]} onValueChange={change} items={[{ value: "turns", children: "Turns" }, { value: "words", children: "Words" }]} />);
    fireEvent.click(screen.getByRole("button", { name: "Words" }));
    expect(change).toHaveBeenLastCalledWith(["words"]);
    fireEvent.click(screen.getByRole("button", { name: "Turns" }));
    expect(change).toHaveBeenLastCalledWith(["turns"]);
  });
});
