import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { DataTable, type Column } from "@ds";

afterEach(cleanup);

const baseCss = () => readFileSync(resolve(import.meta.dirname, "../../../src/design-system/styles/base.css"), "utf8");
const rows = [{ id: "b", name: "Beta", score: 20 }, { id: "a", name: "Alpha", score: 3 }, { id: "n", name: "Missing", score: null }];
const columns: Column<typeof rows[number]>[] = [
  { key: "name", header: "Item", value: r => r.name },
  ...["A", "B", "C", "D"].map((header, i) => ({ key: header, header, value: (r: typeof rows[number]) => r.score, ...(i ? { priority: "low" as const } : {}) })),
  { key: "notes", header: "Notes", value: () => "Reason", priority: "low", sortable: false },
];
const table = () => render(<DataTable rows={rows} columns={columns} rowKey={r => r.id} searchThreshold={0} ariaLabel="Ratings" />);
const names = () => within(screen.getByRole("table")).getAllByRole("row").slice(1).map(row => within(row).getAllByRole("cell")[0].textContent);

it("DataTable sorts numerically in both directions, keeps missing last, resets and searches", () => {
  table();
  const header = screen.getByRole("columnheader", { name: "A" });
  fireEvent.click(header);
  expect(header.getAttribute("aria-sort")).toBe("ascending");
  expect(names()).toEqual(["Alpha", "Beta", "Missing"]);
  fireEvent.keyDown(header, { key: "Enter" });
  expect(header.getAttribute("aria-sort")).toBe("descending");
  expect(names()).toEqual(["Beta", "Alpha", "Missing"]);
  fireEvent.keyDown(header, { key: " " });
  expect(header.getAttribute("aria-sort")).toBe("none");
  expect(names()).toEqual(["Beta", "Alpha", "Missing"]);
  expect(screen.getAllByText("20")[0].getAttribute("data-slot")).toBe("badge");
  fireEvent.change(screen.getByRole("searchbox", { name: "Search" }), { target: { value: "ALPHA" } });
  expect(names()).toEqual(["Alpha"]);
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "absent" } });
  expect(screen.queryByText("No matching rows.")).not.toBeNull();
});

it("DataTable supports custom renderers and filters without changing raw search values", () => {
  render(<DataTable rows={rows} columns={[{ key: "name", header: "Name", value: r => r.name, render: r => <strong>{r.name} rendered</strong> }]} rowKey={r => r.id} searchThreshold={0}
    filters={({ setFilter }) => <button onClick={() => setFilter(r => r.id === "a")}>Only Alpha</button>} />);
  fireEvent.click(screen.getByRole("button", { name: "Only Alpha" }));
  expect(screen.queryByText("Beta rendered")).toBeNull();
  expect(screen.getByText("Alpha rendered").closest("td")?.getAttribute("title")).toBe("Alpha");
});

it("four combo columns mark only the extra combos and notes as low priority and label every cell", () => {
  table();
  for (const label of ["Item", "A"]) expect(screen.getByRole("columnheader", { name: label }).classList.contains("ui-col-low")).toBe(false);
  for (const label of ["B", "C", "D", "Notes"]) {
    expect(screen.getByRole("columnheader", { name: label }).classList.contains("ui-col-low")).toBe(true);
    for (const cell of document.querySelectorAll(`td[data-label="${label}"]`)) expect(cell.classList.contains("ui-col-low")).toBe(true);
  }
  expect(document.querySelectorAll("td[data-label]")).toHaveLength(rows.length * columns.length);
  for (const cell of screen.getAllByRole("cell")) {
    const header = document.getElementById(cell.getAttribute("headers")!);
    expect(header?.textContent).toBe(cell.getAttribute("data-label"));
  }
});

it("ships priority hiding at 1000px and cards showing all columns at 760px", () => {
  const css = baseCss();
  expect(css).toMatch(/@media\s*\(max-width:\s*1000px\)\s*\{\s*\.ui-table \.ui-col-low\s*\{\s*display:\s*none/);
  const cards = css.slice(css.indexOf("@media (max-width: 760px)"));
  expect(cards).toContain(".ui-table td.ui-col-low { display: grid; }");
  expect(cards).toMatch(/\.ui-table, \.ui-table tbody, \.ui-table tr, \.ui-table td\s*\{\s*display:\s*block/);
  expect(cards).toContain(".ui-table-cell-label::before { content: attr(data-label); }");
});

it("DataTable renders the shared Table with no scroll container and contains no overflow escape hatch", () => {
  const { container } = table();
  expect(screen.getByRole("table", { name: "Ratings" }).getAttribute("data-slot")).toBe("table");
  expect(container.querySelector('[data-slot="table-container"]')).toBeNull();
  expect(container.innerHTML).not.toMatch(/overflow-x|overflow(?:\s*:\s*|\s*[-=]\s*)(?:auto|scroll)/);
  const source = readFileSync(resolve(import.meta.dirname, "../../../src/design-system/components/data-table.tsx"), "utf8");
  expect(source).not.toMatch(/overflow-x|overflow\s*:\s*(?:auto|scroll)/);
  const css = baseCss();
  const tableRules = css.slice(css.indexOf("/* DataTable:"));
  expect(tableRules).not.toMatch(/overflow-x|overflow\s*:\s*(?:auto|scroll)/);
});

it("DataTable gives rows ids and opts in to wrapping cells and a sticky header", () => {
  const { container } = render(<DataTable rows={rows} columns={columns} rowKey={r => r.id} rowId={r => `row-${r.id}`} wrapCells stickyHeader searchThreshold={Infinity} />);
  expect(container.querySelector("tr#row-a")).not.toBeNull();
  expect(container.querySelector("table")?.className).toMatch(/ui-table-wrap-cells.*ui-table-sticky/);
  expect(baseCss()).toContain(".ui-table-wrap-cells .ui-cell { white-space: normal");
});
