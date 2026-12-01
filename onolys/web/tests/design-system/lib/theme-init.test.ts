import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { THEME_STORAGE_KEY } from "@ds/constants";

// The committed pre-paint script is a static file: its key literal must stay equal to THEME_STORAGE_KEY.
const script = readFileSync(resolve(import.meta.dirname, "../../../src/design-system/theme-init.js"), "utf8");
const run = () => new Function(script)();

afterEach(() => {
  localStorage.clear();
  delete document.documentElement.dataset.theme;
});

describe("theme-init.js", () => {
  it("reads the same storage key as THEME_STORAGE_KEY", () => {
    expect(script.match(/getItem\("([^"]+)"\)/)?.[1]).toBe(THEME_STORAGE_KEY);
  });

  it("applies a stored light/dark override and ignores junk", () => {
    localStorage.setItem(THEME_STORAGE_KEY, "dark");
    run();
    expect(document.documentElement.dataset.theme).toBe("dark");
    delete document.documentElement.dataset.theme;
    localStorage.setItem(THEME_STORAGE_KEY, "purple");
    run();
    expect(document.documentElement.hasAttribute("data-theme")).toBe(false);
  });
});
