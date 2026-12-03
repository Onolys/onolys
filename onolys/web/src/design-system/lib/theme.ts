import { THEME_STORAGE_KEY } from "../constants";

/** Theme preference: System (no override), Light or Dark. Stored in localStorage; applied as `data-theme` on <html>. */
export type Theme = "system" | "light" | "dark";

const ORDER: Theme[] = ["system", "light", "dark"];

/** Advance from system to light to dark and wrap back to system. */
export function nextTheme(t: Theme): Theme {
  return ORDER[(ORDER.indexOf(t) + 1) % ORDER.length]!;
}

/** Load the stored light or dark override and follow the system if the value is absent, invalid, or inaccessible. */
export function readTheme(): Theme {
  try {
    const v = localStorage.getItem(THEME_STORAGE_KEY);
    return v === "light" || v === "dark" ? v : "system";
  } catch {
    return "system";
  }
}

/** Persist the selected appearance when browser storage is available. */
export function saveTheme(t: Theme): void {
  try {
    localStorage.setItem(THEME_STORAGE_KEY, t);
  } catch {
    /* storage blocked: the choice just won't persist */
  }
}

/** Set the root appearance override for light or dark and clear it to follow the device setting. */
export function applyTheme(t: Theme): void {
  const el = document.documentElement;
  if (t === "system") delete el.dataset.theme;
  else el.dataset.theme = t;
}
