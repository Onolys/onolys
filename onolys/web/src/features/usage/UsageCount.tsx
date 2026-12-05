import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@ds";
import { useUsage } from "./useUsage";
import { remaining, usageLeftText, type Period, type UsageKind } from "./usage";

/** Colour by remaining share of the monthly cap: <25% destructive, 25% to <50% warning, else success. */
export function usageTone(left: number, cap: number): string {
  const pct = cap > 0 ? left / cap : 0;
  if (pct < 0.25) return "text-destructive";
  if (pct < 0.5) return "text-warning";
  return "text-success";
}

/** Compact "x/y" (remaining / monthly limit), plain text (not a button: it is data) with a tooltip on hover. */
export function UsageCountView({ period }: { period: Period }) {
  const left = remaining(period);
  const text = usageLeftText(period);
  return (
    <TooltipProvider>
      <Tooltip>
        <TooltipTrigger asChild>
          <span role="group" aria-label={text} className="cursor-default rounded-sm text-sm font-semibold tabular-nums">
            <span className={usageTone(left, period.cap)}>
              {left}/{period.cap}
            </span>
          </span>
        </TooltipTrigger>
        <TooltipContent>{text}</TooltipContent>
      </Tooltip>
    </TooltipProvider>
  );
}

/** Remaining monthly allowance for one kind; nothing until usage loads. */
export function UsageCount({ kind }: { kind: UsageKind }) {
  const { data } = useUsage();
  return data ? <UsageCountView period={data[kind].month} /> : null;
}
