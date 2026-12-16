import type { ComponentType } from 'react';
import type { components } from '../../generated/schema';
import type { ComboLegendEntry } from '../compareTypes';

type Schema = components['schemas'];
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
  /** Render a table that already provides its own accessible title. */
  standalone?: boolean;
}
