/** Chart theme: every colour is a design-system CSS variable, so charts follow light and dark mode. */
export const CHART_COLORS = {
  ink: "var(--foreground)",
  muted: "var(--muted-foreground)",
  grid: "var(--border)",
  axis: "var(--border)",
  primary: "var(--primary)",
  good: "var(--score-good)",
  fair: "var(--score-fair)",
  low: "var(--score-low)",
  info: "var(--chart-3)",
} as const;

/** Fixed margins so tick labels never clip or overlap the plot: the left gutter always fits "1"-"5" or short labels. */
export const CHART_GUTTER = { top: 12, right: 16, bottom: 32, left: 56 } as const;

/** Inner plot box inside an outer width/height after the fixed gutter. */
export function plotBox(width: number, height: number, gutter: { top: number; right: number; bottom: number; left: number } = CHART_GUTTER) {
  return { left: gutter.left, top: gutter.top, width: Math.max(0, width - gutter.left - gutter.right), height: Math.max(0, height - gutter.top - gutter.bottom) };
}

/** Combo identity colours A, B, C, D, E, F, G (design-system `--chart-N` tokens, colour-blind-safe set; always paired with a letter and a shape). */
export const COMBO_PALETTE = ["var(--chart-1)", "var(--chart-2)", "var(--chart-3)", "var(--chart-4)", "var(--chart-5)", "var(--chart-6)", "var(--chart-7)"] as const;
export const COMBO_SHAPES = ["circle", "square", "triangle", "diamond", "cross", "star", "hexagon"] as const;
export type ComboShape = (typeof COMBO_SHAPES)[number];

export const /** Pick a chart color by legend position and cycle through the palette for larger plots. */ comboColor = (index: number) => COMBO_PALETTE[index % COMBO_PALETTE.length];
export const /** Reuse the marker set in order when the legend has more entries than shapes. */ comboShape = (index: number): ComboShape => COMBO_SHAPES[index % COMBO_SHAPES.length];
/** A, B, … Z, then AA, AB, … (spreadsheet columns) so a 27th combo never repeats A. */
export const /** Keep the same compact label for a combo wherever its legend position is shown. */ comboLetter = (index: number): string => {
  let result = "";
  for (let n = index + 1; n > 0; n = Math.floor((n - 1) / 26)) result = String.fromCharCode(65 + (n - 1) % 26) + result;
  return result;
};
