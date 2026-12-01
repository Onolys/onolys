// Runs before first paint (classic script, allowed by CSP script-src 'self'): applies the saved theme override.
// Committed static copy; the storage key must equal THEME_STORAGE_KEY
// in constants.ts (a design-system test asserts they match).
(function () {
  try {
    var t = localStorage.getItem("onolys-theme");
    if (t === "light" || t === "dark") document.documentElement.dataset.theme = t;
  } catch {
    /* storage blocked: follow the OS */
  }
})();
