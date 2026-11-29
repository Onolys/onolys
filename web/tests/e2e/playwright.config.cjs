// Run (mock mode, needs the Auth emulator): see README.md.
const { defineConfig } = require("@playwright/test");
const path = require("path");

// Temporary migration switch: Task 6 ports the existing specs, then removes this switch.
const STACK = process.env.E2E_STACK === "1";
const PORT = process.env.E2E_PORT || "5173"; // dev:mock server (no CSP): every spec except csp/visual
const CSP_PORT = process.env.E2E_CSP_PORT || "4173"; // built mock app under the exact prod CSP (`vite preview`, headers from vite.config.ts): csp/visual specs
const CSP_SPECS = /(csp|visual)\.spec\.cjs$/;
const RATING_PORT = "5174";
const RATING = process.env.E2E_RATING === "1";
const STACK_CSP_SPECS = /(csp|visual)\.stack\.cjs$/;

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
  projects: STACK ? [
    { name: "e2e", testMatch: "*.stack.cjs", testIgnore: [STACK_CSP_SPECS, /rating\.stack\.cjs$/], use: { baseURL: `http://localhost:${PORT}` } },
    { name: "csp", testMatch: STACK_CSP_SPECS, use: { baseURL: `http://localhost:${CSP_PORT}` } },
    ...(RATING ? [{ name: "rating", testMatch: "rating.stack.cjs", use: { baseURL: `http://localhost:${RATING_PORT}` } }] : []),
  ] : [
    { name: "e2e", testMatch: "*.spec.cjs", testIgnore: CSP_SPECS, use: { baseURL: `http://localhost:${PORT}` } },
    { name: "csp", testMatch: CSP_SPECS, use: { baseURL: `http://localhost:${CSP_PORT}` } },
  ],
  webServer: STACK ? [
    {
      command: "bash api/scripts/dev.sh",
      cwd: path.join(__dirname, "..", "..", ".."),
      env: {
        PORT: "8000",
        GCP_PROJECT: "demo-onolys",
        APP_BASE_URL: `http://localhost:${PORT}`,
        CORS_ORIGINS: `http://localhost:${PORT},http://localhost:${CSP_PORT}${RATING ? `,http://localhost:${RATING_PORT}` : ""}`,
        FIRESTORE_EMULATOR_HOST: "127.0.0.1:8080",
        FIREBASE_AUTH_EMULATOR_HOST: "127.0.0.1:9099",
      },
      url: "http://127.0.0.1:8000/v1/healthz",
      reuseExistingServer: false,
      // Let Firebase CLI stop its Java child before Playwright kills the server group.
      gracefulShutdown: { signal: "SIGTERM", timeout: 10_000 },
      timeout: 120_000,
    },
    {
      command: `npm run dev:local -- --port ${PORT} --strictPort`,
      cwd: path.join(__dirname, "..", ".."),
      url: `http://localhost:${PORT}`,
      reuseExistingServer: false,
      timeout: 60_000,
    },
    {
      command: `npm run build -- --mode stack --outDir node_modules/.cache/csp-stack-preview --emptyOutDir && npx vite preview --mode stack --outDir node_modules/.cache/csp-stack-preview --port ${CSP_PORT} --strictPort`,
      cwd: path.join(__dirname, "..", ".."),
      url: `http://localhost:${CSP_PORT}`,
      reuseExistingServer: false,
      timeout: 180_000,
    },
    ...(RATING ? [{
      command: `npm run dev:local -- --port ${RATING_PORT} --strictPort`,
      cwd: path.join(__dirname, "..", ".."),
      env: { VITE_RATING_ENABLED: "true" },
      url: `http://localhost:${RATING_PORT}`,
      reuseExistingServer: false,
      timeout: 60_000,
    }] : []),
  ] : [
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
