import type { ComponentType, ReactNode } from 'react';
import type { components } from '../../generated/schema';
import type { ComboLegendEntry } from '../compareTypes';

type Schema = components['schemas'];
export type NA = Schema['ReportRow']['na'];
export type ReportRow = Schema['ReportRow'];
export type Cohort = Schema['ComparePairing'];
export type ReportSection = Schema['ReportSection'];
export type ReportMeta = Schema['ReportMeta'];
export type Report = Schema['Report'];

/** What every chart receives: the section's rows, its `with` options, the combo legend, the cohort and notes. */
export interface ChartProps<O = Record<string, unknown>> {
  rows: ReportRow[]; options: O; combos: ComboLegendEntry[]; cohort: Cohort | null; notes: string[];
  /** Display name per Compare item ID. */
  labels: Record<string, string>;
}
export interface ChartDef<O = Record<string, unknown>> {
  id: string;
  Component: ComponentType<ChartProps<O>>;
  /** Pivot spec of the "Show data" table twin: item rows by combo columns, rendered by `ComboValueTable`. */
  pivot: (props: ChartProps<O>) => PivotSpec;
}

/** One value in a `ComboValueTable` cell: the shown text, the sortable number, an optional inline bar (0..1) and a small note beneath. */
export interface PivotCell { value: number | null; text: string; bar?: number | null; note?: ReactNode; na?: boolean }
/** What a chart supplies for its data twin: one row per item, one column per combo (key '' = not combo-specific). */
export interface PivotSpec {
  itemHeader: string;
  /** Appended to each combo column header (e.g. "F1"). */
  valueLabel?: string;
  /** Column header overrides by combo key (default: the combo letter). */
  columnLabels?: Record<string, string>;
  items: { key: string; label: string }[];
  combos: string[];
  cell: (item: string, combo: string) => PivotCell | undefined;
  /** Footer notes under the table. */
  notes?: string[];
}
