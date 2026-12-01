/** Chart theme: light mode only. Values mirror the mockup tokens (mockups/lib.js) and the shared design-system tokens. */
export const CHART_COLORS = {
  ink: "#171c1c",
  muted: "#536160",
  grid: "#d3dbda",
  axis: "#6e7e7c",
  primary: "#0b5f5a",
  good: "#175b42",
  fair: "#71500a",
  low: "#8a3030",
  info: "#1d4f91",
} as const;

/** Fixed margins so tick labels never clip or overlap the plot: the left gutter always fits "1"-"5" or short labels. */
export const CHART_GUTTER = { top: 12, right: 16, bottom: 32, left: 56 } as const;

/** Inner plot box inside an outer width/height after the fixed gutter. */
export function plotBox(width: number, height: number, gutter: { top: number; right: number; bottom: number; left: number } = CHART_GUTTER) {
  return { left: gutter.left, top: gutter.top, width: Math.max(0, width - gutter.left - gutter.right), height: Math.max(0, height - gutter.top - gutter.bottom) };
}

/** Combo identity colours A, B, C, D, E, F, G (colour-blind-safe set; always paired with a letter and a shape). */
export const COMBO_PALETTE = ["#0b5f5a", "#b45309", "#1d4f91", "#7a3f98", "#a3185f", "#4d7c0f", "#0e7490"] as const;
export const COMBO_SHAPES = ["circle", "square", "triangle", "diamond", "cross", "star", "hexagon"] as const;
export type ComboShape = (typeof COMBO_SHAPES)[number];

export const comboColor = (index: number) => COMBO_PALETTE[index % COMBO_PALETTE.length];
export const comboShape = (index: number): ComboShape => COMBO_SHAPES[index % COMBO_SHAPES.length];
/** A, B, … Z, then AA, AB, … (spreadsheet columns) so a 27th combo never repeats A. */
export const comboLetter = (index: number): string => {
  let result = "";
  for (let n = index + 1; n > 0; n = Math.floor((n - 1) / 26)) result = String.fromCharCode(65 + (n - 1) % 26) + result;
  return result;
};
