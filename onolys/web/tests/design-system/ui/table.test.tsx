import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@ds";

it("renders a wrapping table with labelled cells and no scroll wrapper", () => {
  const { container } = render(
    <Table aria-label="Scores">
      <TableHeader><TableRow><TableHead id="score">Score</TableHead></TableRow></TableHeader>
      <TableBody><TableRow><TableCell label="Score" headers="score">Observed value</TableCell></TableRow></TableBody>
    </Table>,
  );
  const table = screen.getByRole("table", { name: "Scores" });
  const header = screen.getByRole("columnheader", { name: "Score" });
  const cell = screen.getByRole("cell", { name: "Observed value" });
  expect(table.parentElement).toBe(container);
  expect(header).toHaveAttribute("scope", "col");
  expect(cell).toHaveAttribute("headers", header.id);
  expect(cell.querySelector(".ui-table-cell-label")).toHaveAttribute("aria-hidden", "true");
  expect(cell).toHaveClass("whitespace-normal");
});
