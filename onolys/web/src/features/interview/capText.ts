import { formatBlockingReset, type Blocking } from "../usage/usage";

/** The message under a disabled "Start AI Interview": the monthly cap is spent and when it resets. */
export function interviewCapText(b: Blocking): string {
  const reset = formatBlockingReset(b);
  const tail = reset ? ` It resets on ${reset}.` : "";
  return `You've reached this month's AI interview limit.${tail}`;
}
