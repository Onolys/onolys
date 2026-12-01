// @vitest-environment jsdom
import { cleanup, render } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { StatTile } from "@/ui/StatTile";

afterEach(cleanup);

it("StatTile shows label, value and sub; zero is muted", () => {
  const { container, rerender } = render(<StatTile label="Failed" value={0} sub="of 12" />);
  const tile = container.querySelector(".ui-stat")!;
  expect(tile.textContent).toContain("Failed");
  expect(tile.textContent).toContain("of 12");
  expect(container.querySelector(".ui-stat-value")!.classList.contains("ui-zero")).toBe(true);
  rerender(<StatTile label="Failed" value={3} />);
  expect(container.querySelector(".ui-stat-value")!.classList.contains("ui-zero")).toBe(false);
});
