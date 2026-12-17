// Shared by csp.spec.cjs and visual.spec.cjs (the `csp` project: stack build under the production CSP plus loopback connections, see playwright.config.cjs).
const path = require("path");
const fs = require("fs");
const AxeBuilder = require("@axe-core/playwright").default;
const { reactDev } = require("./playwright-stack.cjs");

const WEBKIT_FIRESTORE_TEARDOWN = /Fetch API cannot load .*127\.0\.0\.1:8080\/google\.firestore.*access control checks/;
const SHOTS = path.join(__dirname, "test-results", "shots"); // gitignored; uploaded by the CI web-e2e job

/** Record every CSP violation: the DOM `securitypolicyviolation` event (survives navigations via an init script) and CSP console errors. */
async function watchCsp(page) {
  const violations = [];
  page.on("console", (m) => {
    if (/content security policy|refused to (load|apply|execute|connect|create)/i.test(m.text())) violations.push(`console: ${m.text().slice(0, 300)}`);
  });
  if (reactDev) { // diagnostic build: print the full React error and component stack, which the 300-character violation text cuts off
    page.on("console", (m) => { if (m.type() === "error") console.log(`[react-dev console.error] ${m.text()}`); });
    page.on("pageerror", (e) => console.log(`[react-dev pageerror] ${e.stack || e}`));
  }
  page.on("pageerror", (e) => {
    // WebKit reports the Firestore emulator long-poll aborted at teardown as a pageerror; connect-src already allows it.
    if (WEBKIT_FIRESTORE_TEARDOWN.test(String(e))) return;
    violations.push(`pageerror: ${String(e).slice(0, 300)}`);
  });
  await page.addInitScript(() => {
    window.__csp = [];
    document.addEventListener("securitypolicyviolation", (e) => {
      window.__csp.push(`${e.violatedDirective} blocked ${e.blockedURI || "inline"} (${e.sourceFile || ""}:${e.lineNumber || 0})`);
    });
  });
  const domViolations = () => page.evaluate(() => window.__csp || []).catch(() => []);
  return {
    async all() {
      return [...violations, ...(await domViolations()).map((v) => `dom: ${v}`)];
    },
    /**
     * Run `fn` (a screenshot) and drop the inline-style violations it causes itself. WebKit's `page.screenshot` appends a
     * `<style>` to the page (Playwright `shouldToggleStyleSheetToSyncAnimations`), which the strict `style-src 'self'`
     * correctly blocks: harness noise, not an app violation. Violations seen before `fn` are kept.
     */
    async ignoreStyleInjectionDuring(fn) {
      const consoleBefore = violations.length;
      const domBefore = (await domViolations()).length;
      await fn();
      await domViolations(); // round-trip so queued console messages are delivered
      const injected = (v) => /style-src|stylesheet/i.test(v);
      const kept = violations.slice(consoleBefore).filter((v) => !injected(v));
      violations.length = consoleBefore;
      violations.push(...kept);
      await page.evaluate((n) => { window.__csp = window.__csp.slice(0, n).concat(window.__csp.slice(n).filter((v) => !/style-src/i.test(v))); }, domBefore).catch(() => {});
    },
  };
}

/** axe color-contrast + critical violations in the current scheme; returns violation summaries. */
async function axeGate(page) {
  const { violations } = await new AxeBuilder({ page }).analyze();
  return violations
    .filter((v) => v.id === "color-contrast" || v.impact === "critical")
    .map((v) => `${v.id} (${v.impact}) x${v.nodes.length}: ${v.nodes.slice(0, 4).map((n) => n.target.join(" ") + " :: " + (n.any[0] && n.any[0].message || "")).join(" | ")}`);
}

async function shotTo(page, name, csp, { fullPage = true } = {}) {
  if (process.env.E2E_SHOTS !== "1") return;
  fs.mkdirSync(SHOTS, { recursive: true });
  const shoot = () => page.screenshot({
    path: path.join(SHOTS, `${name}.png`),
    fullPage,
    animations: "disabled",
  });
  await (csp ? csp.ignoreStyleInjectionDuring(shoot) : shoot());
}

module.exports = { SHOTS, watchCsp, axeGate, shotTo };
