import type { ComboLegendEntry } from '../compareTypes';
import type { ReportRow } from './types';

export const DETECTION_COST_HINT = 'Includes usage recorded during retries and for failed or cancelled units.';

const METRIC_LABELS: Record<string, string> = {
  count_error: 'Count error', globals_exact: 'Globals exact match', line_accuracy: 'Line match accuracy', macro_f1: 'Line match macro F1',
  ops_cost: 'Cost', ops_time: 'Time', ops_failures: 'Fails', level_agreement: 'Same MITI level', repeat_agreement: 'Repeat agreement',
  clinician_detection_accuracy: 'Detection accuracy', detection_cost: 'Cost', detection_item: 'Detection',
};
const ITEM_LABELS: Record<string, string> = { reflection_question_ratio: 'R:Q', pct_cr: '%CR', technical: 'Technical', relational: 'Relational', cct: 'Cultivating change talk', sst: 'Softening sustain talk', partnership: 'Partnership', empathy: 'Empathy' };
export const /** Use the report's readable MITI terminology when available and fall back to the raw ID. */ itemLabel = (item: string) => ITEM_LABELS[item] ?? item;
export const /** Append the item name to a metric heading when the score is item-specific. */ metricLabel = (row: Pick<ReportRow, 'metric' | 'item'>) => `${METRIC_LABELS[row.metric] ?? row.metric}${row.item ? ` · ${itemLabel(row.item)}` : ''}`;

export const /** Round chart values to hundredths without padding them with trailing zeroes. */ round2 = (v: number) => Math.round(v * 100) / 100;
export const /** Convert an agreement fraction to a whole percentage for display. */ pct = (v: number) => `${Math.round(v * 100)}%`;
export const /** Format dollar amounts, with extra precision for short model calls. */ usd = (v: number, precision = 3) => `$${v.toFixed(precision)}`;
export const /** Show elapsed time in seconds with a single decimal place. */ seconds = (v: number) => `${v.toFixed(1)} s`;

/** Use the combo's saved legend position for styling, with its array position or zero as a fallback. */
export function comboIndex(combos: ComboLegendEntry[], key: string) {
 const index = combos.findIndex(entry => entry.combo.combo_key === key);
 return combos[index]?.index ?? Math.max(0, index);
}
export const /** Use the assigned legend letter for compact display, falling back to the combo key. */ comboLetterOf = (combos: ComboLegendEntry[], key: string) => combos.find(e => e.combo.combo_key === key)?.letter ?? key;
export const /** Read numeric report metadata without coercing text or treating missing data as zero. */ num = (v: unknown): number | null => (typeof v === 'number' ? v : null);
export const /** Deduplicate values while retaining their first appearance in the input. */ uniq = <T,>(values: Iterable<T>): T[] => [...new Set(values)];
/** Order codes by the report's canonical code list, with any unlisted code after them alphabetically, so the order never depends on input order. */
export function orderCodes(present: Iterable<string>, canonical: readonly string[]): string[] {
  const codes = new Set(present);
  return [...canonical.filter(id => codes.has(id)), ...[...codes].filter(id => !canonical.includes(id)).sort()];
}

const PERCENT = new Set(['clinician_detection_accuracy', 'globals_exact', 'line_accuracy', 'level_agreement', 'repeat_agreement']);
/** A row's value as the tables show it. */
export function fmtRow(row: ReportRow): string {
  if (row.value === null) return 'n/a';
  if (PERCENT.has(row.metric)) return pct(row.value);
  if (row.metric === 'detection_cost') return usd(row.value, 6);
  if (row.metric === 'ops_cost') return usd(row.value);
  if (row.metric === 'ops_time') return seconds(row.value);
  return String(round2(row.value));
}
