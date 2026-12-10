/** Usage helpers: pure functions over the `GET /usage` shape. */
import type { components } from "../../api/schema";
import { formatDate } from "@ds";

export type Usage = components["schemas"]["Usage"];
export type Period = components["schemas"]["Period"];
export type UsageKind = keyof Usage;

/** What is left in a period, never below zero. */
export function remaining(period: Period): number {
  return Math.max(0, period.cap - period.used);
}

export interface Blocking {
  period: Period;
}

/** The exhausted monthly period for a kind, else null (also null until usage loads). */
export function blockingPeriod(usage: Usage | undefined, kind: UsageKind): Blocking | null {
  if (!usage) return null;
  const month = usage[kind].month;
  return remaining(month) === 0 ? { period: month } : null;
}

/** "3 of 5 left this month". */
export function usageLeftText(period: Period): string {
  return `${remaining(period)} of ${period.cap} left this month`;
}

/** Display the calendar date of the monthly reset in UTC. */
export function formatResetDate(resetsAt: string | undefined): string | undefined {
  if (!resetsAt || Number.isNaN(new Date(resetsAt).getTime())) return undefined;
  return `${formatDate(resetsAt, { timeZone: "UTC" })} (UTC)`;
}

/** The reset date of an exhausted period, for display. */
export function formatBlockingReset(b: Blocking | null): string | undefined {
  return b ? formatResetDate(b.period.resets_at) : undefined;
}
