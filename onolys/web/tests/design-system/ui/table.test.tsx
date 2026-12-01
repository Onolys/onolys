import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import { Table } from "@ds";

it("Table retains its default scroll container for existing callers", () => {
  const { container } = render(<Table><tbody><tr><td>Cell</td></tr></tbody></Table>);
  expect(container.querySelector('[data-slot="table-container"]')).toHaveClass("overflow-x-auto");
});
