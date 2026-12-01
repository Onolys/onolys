import { expect, it } from "vitest";
import { comboLetter } from "@/ui/chart/theme";

it("labels combos A..Z, then AA, AB.. like spreadsheet columns", () => {
  expect([0, 25, 26, 27, 51, 52].map(comboLetter)).toEqual(["A", "Z", "AA", "AB", "AZ", "BA"]);
});
