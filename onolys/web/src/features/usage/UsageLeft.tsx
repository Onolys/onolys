import { useUsage } from "./useUsage";
import { usageLeftText, type UsageKind } from "./usage";

/** "3 of 5 left this month" for one kind; nothing until usage loads. */
export function UsageLeft({ kind }: { kind: UsageKind }) {
  const { data } = useUsage();
  return data ? <span>{usageLeftText(data[kind].month)}</span> : null;
}
