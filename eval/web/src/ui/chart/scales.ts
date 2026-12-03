import { scaleLinear } from "@visx/scale";

/** Map chart values to plot coordinates, with optional rounding of domain bounds to tidy ticks. */
export function linearScale({ domain, range, nice = false }: { domain: [number, number]; range: [number, number]; nice?: boolean }) {
  return scaleLinear<number>({ domain, range, nice });
}
