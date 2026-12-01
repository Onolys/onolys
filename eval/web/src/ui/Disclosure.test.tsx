// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { Disclosure } from "./Disclosure";

afterEach(cleanup);

it("Disclosure supports initially expanded content", () => {
  render(<Disclosure label="Show legend" defaultOpen><p>Legend</p></Disclosure>);
  expect(screen.getByRole("button", { name: "Show legend" }).getAttribute("aria-expanded")).toBe("true");
  expect(screen.queryByText("Legend")).not.toBeNull();
});

it("Disclosure mounts content only when expanded and connects its button", () => {
  render(<Disclosure label="Show data"><p>Details</p></Disclosure>);
  const button = screen.getByRole("button", { name: "Show data" });
  expect(button.getAttribute("aria-expanded")).toBe("false");
  expect(screen.queryByText("Details")).toBeNull();
  fireEvent.click(button);
  expect(button.getAttribute("aria-expanded")).toBe("true");
  expect(document.getElementById(button.getAttribute("aria-controls")!)?.textContent).toBe("Details");
  fireEvent.click(button);
  expect(screen.queryByText("Details")).toBeNull();
});
