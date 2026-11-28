// Run (mock mode, needs the Auth emulator): see README.md.
const { defineConfig } = require("@playwright/test");
const path = require("path");

const PORT = process.env.E2E_PORT || "5173"; // dev:mock server (no CSP): every spec except csp/visual
const CSP_PORT = process.env.E2E_CSP_PORT || "4173"; // built mock app under the exact prod CSP (`vite preview`, headers from vite.config.ts): csp/visual specs
const CSP_SPECS = /(csp|visual)\.spec\.cjs$/;

module.exports = defineConfig({
  testDir: __dirname,
  outputDir: path.join(__dirname, "test-results"), // vite ignores **/test-results/**; other writes under web/ trigger a full reload
  fullyParallel: true, // every test is independent (own context, own emulator user, MSW state in the page): safe for --shard=i/n
  forbidOnly: !!process.env.CI,
  retries: 0,
  workers: process.env.CI ? 2 : 4,
  timeout: 90_000,
  expect: { timeout: 8_000 },
  reporter: process.env.CI ? "github" : [["list"]],
  grepInvert: process.env.CI ? /@live/ : undefined, // no @live specs remain; guards against re-adding emulator-only tests to CI
  use: {
    baseURL: `http://localhost:${PORT}`, // must be `localhost`, not 127.0.0.1 (api CORS)
    browserName: process.env.E2E_BROWSER || "chromium",
    deviceScaleFactor: 1,
    viewport: { width: 1280, height: 720 },
    trace: "off",
  },
  projects: [
    { name: "e2e", testMatch: "*.spec.cjs", testIgnore: CSP_SPECS, use: { baseURL: `http://localhost:${PORT}` } },
    { name: "csp", testMatch: CSP_SPECS, use: { baseURL: `http://localhost:${CSP_PORT}` } },
  ],
  webServer: [
    {
      command: `npm run dev:mock -- --port ${PORT} --strictPort`,
      cwd: path.join(__dirname, "..", ".."),
      url: `http://localhost:${PORT}`,
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
    },
    {
      // Build outside the vite-watched tree (node_modules/.cache) so it cannot reload the dev server's pages.
      command: `npm run build -- --mode mock --outDir node_modules/.cache/csp-preview --emptyOutDir && npx vite preview --mode mock --outDir node_modules/.cache/csp-preview --port ${CSP_PORT} --strictPort`,
      cwd: path.join(__dirname, "..", ".."),
      url: `http://localhost:${CSP_PORT}`,
      reuseExistingServer: !process.env.CI,
      timeout: 180_000,
    },
  ],
});
