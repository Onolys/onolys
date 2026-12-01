import { scaleLinear } from "@visx/scale";

export function linearScale({ domain, range, nice = false }: { domain: [number, number]; range: [number, number]; nice?: boolean }) {
  return scaleLinear<number>({ domain, range, nice });
}
