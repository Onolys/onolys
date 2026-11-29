import { describe, expect, it } from "vitest";
import { DEFAULT_LANGUAGE, LANGUAGES } from "@/features/upload/config";

describe("language list", () => {
  it("offers auto-detect plus the two English variants, defaulting to auto", () => {
    expect(LANGUAGES.map((l) => l.value)).toEqual(["auto", "en-US", "en-GB"]);
    expect(DEFAULT_LANGUAGE).toBe("auto");
  });
});
