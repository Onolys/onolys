import type { ChartDef } from './types';

// Plain map: a duplicate id fails at import, an unknown id is reported by ReportView.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const CHARTS = new Map<string, ChartDef<any>>();

/** Register the renderer and data view for a chart ID, rejecting duplicate IDs at import. */
export function registerChart<O>(def: ChartDef<O>): void {
  if (CHARTS.has(def.id)) throw new Error(`duplicate chart id ${def.id}`);
  CHARTS.set(def.id, def);
}
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export const /** Find the renderer and data view for a report section's configured chart ID. */ getChart = (id: string): ChartDef<any> | undefined => CHARTS.get(id);
