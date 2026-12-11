import type { ReactNode } from 'react';
import { ComboTag } from '../../ui/ComboTag';
import type { ComboLegendEntry } from '../compareTypes';
import type { NA, PivotCell, PivotSpec, ReportRow } from './types';

export const DETECTION_COST_HINT = 'Includes usage recorded during retries and for failed or cancelled units.';

export const METRIC_LABELS: Record<string, string> = {
  count_error: 'Count error', globals_exact: 'Globals exact match', line_accuracy: 'Line match accuracy', macro_f1: 'Line match macro F1',
  ops_cost: 'Cost', ops_time: 'Time', ops_failures: 'Fails', level_agreement: 'Same MITI level', repeat_agreement: 'Repeat agreement',
  baseline: 'Inter-rater agreement', frontier: 'Cost per run', error_vs_length: 'Count error', interview_miss: 'Count error',
  clinician_detection_accuracy: 'Detection accuracy', detection_cost: 'Cost', detection_item: 'Detection',
};
export const ITEM_LABELS: Record<string, string> = { reflection_question_ratio: 'R:Q', pct_cr: '%CR', technical: 'Technical', relational: 'Relational', cct: 'Cultivating change talk', sst: 'Softening sustain talk', partnership: 'Partnership', empathy: 'Empathy' };
export const /** Use the report's readable MITI terminology when available and fall back to the raw ID. */ itemLabel = (item: string) => ITEM_LABELS[item] ?? item;
export const /** Append the item name to the metric heading except for item-miss rows. */ metricLabel = (row: Pick<ReportRow, 'metric' | 'item'>) => `${METRIC_LABELS[row.metric] ?? row.metric}${row.item && row.metric !== 'item_miss' ? ` · ${itemLabel(row.item)}` : ''}`;

export const /** Include the server's reason beside the unavailable-value label when provided. */ naText = (na: NA | undefined) => `n/a${na ? ` - ${na.reason}` : ''}`;
export const /** Round chart values to hundredths without padding them with trailing zeroes. */ round2 = (v: number) => Math.round(v * 100) / 100;
export const /** Convert an agreement fraction to a whole percentage for display. */ pct = (v: number) => `${Math.round(v * 100)}%`;
export const /** Format dollar amounts, with extra precision for short model calls. */ usd = (v: number, precision = 3) => `$${v.toFixed(precision)}`;
export const /** Show elapsed time in seconds with a single decimal place. */ seconds = (v: number) => `${v.toFixed(1)} s`;
/** Signed bias as displayed ("+2", "-1"); null when it rounds to 0 so a zero bias is never shown as "+0". */
export const /** Suppress a heatmap bias annotation when it rounds to zero hundredths. */ signed = (v: number) => { const r = round2(v); return r === 0 ? null : r > 0 ? `+${r}` : String(r); };

/** Use the combo's saved legend position for styling, with its array position or zero as a fallback. */
export function comboIndex(combos: ComboLegendEntry[], key: string) {
 const index = combos.findIndex(entry => entry.combo.combo_key === key);
 return combos[index]?.index ?? Math.max(0, index);
}
export const /** Use the assigned legend letter for compact display, falling back to the combo key. */ comboLetterOf = (combos: ComboLegendEntry[], key: string) => combos.find(e => e.combo.combo_key === key)?.letter ?? key;
export const /** Use the descriptive legend text where available and fall back to the combo key. */ comboLabelOf = (combos: ComboLegendEntry[], key: string) => combos.find(e => e.combo.combo_key === key)?.label ?? key;
export const /** Render a combo's label and visual style using its entry in the report legend. */ comboTag = (combos: ComboLegendEntry[], key: string): ReactNode => <ComboTag index={comboIndex(combos, key)} letter={comboLetterOf(combos, key)} />;
export const /** Read numeric report metadata without coercing text or treating missing data as zero. */ num = (v: unknown): number | null => (typeof v === 'number' ? v : null);
export const /** Deduplicate values while retaining their first appearance in the input. */ uniq = <T,>(values: Iterable<T>): T[] => [...new Set(values)];

const PERCENT = new Set(['clinician_detection_accuracy', 'globals_exact', 'line_accuracy', 'level_agreement', 'repeat_agreement']);
/** A row's value as the tables show it. */
export function fmtRow(row: ReportRow): string {
  if (row.value === null) return 'n/a';
  if (PERCENT.has(row.metric)) return pct(row.value);
  if (row.metric === 'detection_item') return `${row.value}/${row.n}`;
  if (row.metric === 'detection_cost') return usd(row.value, 6);
  if (row.metric === 'ops_cost') return usd(row.value);
  if (row.metric === 'ops_time') return seconds(row.value);
  return String(round2(row.value));
}

/** Skip best marks for per-session detection counts and costs, which depend on repeat coverage. */
export function hasBestMark(row: ReportRow): boolean {
  return row.best && row.metric !== 'detection_item' && (row.metric !== 'detection_cost' || !row.session);
}

/**
 * Default pivot of uniform report rows: one item per metric/item/session, one column per combo (a trailing "All" column when rows carry no combo).
 * `note` adds chart-specific detail beneath the value; n, best and the n/a reason are added here.
 */
export function pivotRows(rows: ReportRow[], combos: ComboLegendEntry[], o: { itemHeader?: string; item?: (r: ReportRow) => { key: string; label: string }; note?: (r: ReportRow) => string | null | undefined; notes?: string[] } = {}): PivotSpec {
  const itemOf = o.item ?? ((r: ReportRow) => ({ key: `${r.metric}|${r.item ?? ''}|${r.session ?? ''}`, label: `${metricLabel(r)}${r.session ? ` · ${r.session}` : ''}` }));
  const items: { key: string; label: string }[] = [];
  const cells = new Map<string, PivotCell>();
  const at = (item: string, combo: string) => `${item}\u0000${combo}`;
  for (const r of rows) {
    const base = itemOf(r);
    let key = base.key;
    for (let k = 2; cells.has(at(key, r.combo)); k++) key = `${base.key}#${k}`;
    if (!items.some(i => i.key === key)) items.push({ key, label: base.label });
    const usable = !r.na && r.value !== null;
    const note = [usable ? o.note?.(r) : null, usable && r.metric !== 'detection_item' ? (r.of > 0 ? `${r.n} of ${r.of} paired` : `n=${r.n}`) : r.na?.reason, usable && hasBestMark(r) ? '★ best' : null].filter(Boolean).join(' · ');
    cells.set(at(key, r.combo), { value: usable ? r.value : null, text: usable ? fmtRow(r) : 'n/a', note: note || undefined, na: !usable });
  }
  const present = new Set(rows.map(r => r.combo));
  const keys = [...combos.map(c => c.combo.combo_key).filter(k => present.has(k)), ...[...present].filter(k => k && !combos.some(c => c.combo.combo_key === k))];
  if (present.has('')) keys.push('');
  return { itemHeader: o.itemHeader ?? 'Item', items, combos: keys, cell: (item, combo) => cells.get(at(item, combo)), notes: o.notes };
}
