import { UsageMeter } from "@ds";
import { useUsage } from "./useUsage";
import type { UsageKind } from "./usage";

/** Remaining monthly allowance for one kind as a meter ("3 of 5 left this month"); nothing until usage loads. */
export function UsageBar({ kind, label }: { kind: UsageKind; label: string }) {
  const { data } = useUsage();
  return data ? <UsageMeter label={label} used={data[kind].month.used} cap={data[kind].month.cap} periodLabel="this month" /> : null;
}
