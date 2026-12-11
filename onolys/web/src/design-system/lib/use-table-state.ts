import { useMemo, useState } from "react";
import { cellText, useSearchFilter, type Cell, type SearchColumn } from "./use-search-filter";
export type SortDir = "asc" | "desc";
export type SortState = { key: string; dir: SortDir } | null;
export type SortableColumn<T> = SearchColumn<T> & { key: string; sortable?: boolean };

/** Sort pairs of numbers arithmetically and use case-insensitive locale ordering with numeric segments for other cells. */
function compare(a: Cell, b: Cell): number {
  if (typeof a === "number" && typeof b === "number") return a - b;
  return cellText(a).localeCompare(cellText(b), undefined, { numeric: true, sensitivity: "base" });
}

/** Search and sort state for a table. Sort cycles asc -> desc -> none; null/empty values always sort last. */
export function useTableState<T>(rows: readonly T[], columns: readonly SortableColumn<T>[]) {
  const { query, setQuery, visible: matches } = useSearchFilter(rows, columns);
  const [sort, setSort] = useState<SortState>(null);

  const toggleSort = (key: string) => setSort((s) => (s?.key !== key ? { key, dir: "asc" } : s.dir === "asc" ? { key, dir: "desc" } : null));

  const visible = useMemo(() => {
    const col = sort && columns.find((c) => c.key === sort.key);
    if (sort && col?.value) {
      const get = col.value;
      const sign = sort.dir === "asc" ? 1 : -1;
      return matches.map((r, i) => ({ r, i })).sort((x, y) => {
        const a = get(x.r), b = get(y.r);
        const an = a == null || a === "", bn = b == null || b === "";
        if (an || bn) return an && bn ? x.i - y.i : an ? 1 : -1;
        return sign * compare(a, b) || x.i - y.i;
      }).map((e) => e.r);
    }
    return matches;
  }, [matches, columns, sort]);

  return { visible, query, setQuery, sort, toggleSort };
}
