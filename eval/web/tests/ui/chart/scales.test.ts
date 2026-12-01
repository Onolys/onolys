import { expect, it } from "vitest";
import { linearScale } from "@/ui/chart/scales";

it("linearScale produces round ticks and nice domains", () => {
  const s = linearScale({ domain: [0, 97], range: [0, 100], nice: true });
  expect(s.domain()).toEqual([0, 100]);
  expect(s.ticks(5)).toEqual([0, 20, 40, 60, 80, 100]);
});
