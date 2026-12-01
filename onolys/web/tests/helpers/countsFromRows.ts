/** Per-code counts across coded transcript rows. */
export const countsFromRows = (rows: readonly { codes: readonly { item_id: string }[] }[]) => {
  const out: Record<string, number> = {};
  for (const r of rows) for (const c of r.codes) out[c.item_id] = (out[c.item_id] ?? 0) + 1;
  return out;
};
