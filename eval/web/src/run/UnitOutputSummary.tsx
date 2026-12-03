import { NOTE } from '@ds';

type Entry = { label: string; value: string };

const /** Read a saved report entry as keyed data only when it is a non-null, non-array object. */ obj = (value: unknown): Record<string, unknown> | null => value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : null;
const /** Keep only object entries in a report list and treat missing or malformed lists as empty. */ list = (value: unknown) => Array.isArray(value) ? value.map(obj).filter((item): item is Record<string, unknown> => item !== null) : [];

/** Unit codes (count per behaviour) and globals (score per item) read from a saved report; empty when the output has neither. */
export function unitOutputEntries(output: unknown): { codes: Entry[]; globals: Entry[] } {
  const report = obj(output);
  const codes = list(report?.behaviours).flatMap(row => typeof row.item_id === 'string' && typeof row.instances_total === 'number' ? [{ label: row.item_id, value: String(row.instances_total) }] : []);
  const globals = list(report?.globals).flatMap(row => {
    if (typeof row.item_id !== 'string') return [];
    const score = obj(row.onolys)?.score;
    return [{ label: row.item_id, value: typeof score === 'number' ? String(score) : 'n/a' }];
  });
  return { codes, globals };
}

/** Formatted codes and globals above the raw JSON. */
export function UnitOutputSummary({ codes, globals }: ReturnType<typeof unitOutputEntries>) {
  const group = (title: string, entries: Entry[]) => entries.length > 0 && <section aria-label={title}>
    <h3 className={NOTE}>{title}</h3>
    <dl className="grid grid-cols-[max-content_1fr] gap-x-4">{entries.map(entry => <div key={entry.label} className="contents"><dt>{entry.label}</dt><dd>{entry.value}</dd></div>)}</dl>
  </section>;
  return <div className="grid gap-3">{group('Codes', codes)}{group('Globals', globals)}</div>;
}
