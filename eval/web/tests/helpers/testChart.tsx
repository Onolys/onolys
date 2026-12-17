import type { ComboLegendEntry } from '@/compare/compareTypes';
import type { Report } from '@/compare/report/types';

export const legendOf = (report: Report): ComboLegendEntry[] => report.meta.combos.map((combo, i) => ({ combo, letter: String.fromCharCode(65 + i), label: combo.combo_key }));

/** Failed-run exclusions for one combo, as the backend reports them (every planned run failed). */
export const failAll = (report: Report, combo: string, code = 'invalid_parameters') => {
  const { sessions, repeats } = report.meta.header;
  const failedUnits = sessions * repeats;
  report.meta.combos = report.meta.combos.map(entry => entry.combo_key === combo
    ? { ...entry, status: 'failed', failed_units: failedUnits }
    : entry);
  report.meta.excluded = Array.from({ length: failedUnits }, (_, i) => ({ session_id: `s${i}`, combo_key: combo, reason: 'failed', failed_code: code }));
};
