// Native Playwright runs the local API, Firebase emulators, and stack-mode web servers.
const { defineConfig } = require("@playwright/test");
const path = require("path");
const PORT = process.env.E2E_PORT || "5173";
const CSP_PORT = process.env.E2E_CSP_PORT || "4173";
const RATING_PORT = "5174";
const CSP_SPECS = /(csp|visual|interview)\.spec\.cjs$/;

module.exports = defineConfig({
  testDir: __dirname,
  outputDir: path.join(__dirname, "test-results"), // vite ignores **/test-results/**; other writes under web/ trigger a full reload
  fullyParallel: true, // every test is independent (own context and fresh emulator user): safe for --shard=i/n
  forbidOnly: !!process.env.CI,
  retries: 0,
  workers: process.env.CI ? 3 : 4,
  timeout: 90_000,
  expect: { timeout: 8_000 },
  reporter: process.env.CI ? "github" : [["list"]],
  use: {
    baseURL: `http://localhost:${PORT}`, // must be `localhost`, not 127.0.0.1 (api CORS)
    browserName: process.env.E2E_BROWSER || "chromium",
    deviceScaleFactor: 1,
    viewport: { width: 1280, height: 720 },
    trace: "off",
  },
  projects: [
    { name: "e2e", testMatch: "*.spec.cjs", testIgnore: [CSP_SPECS, /rating\.spec\.cjs$/], use: { baseURL: `http://localhost:${PORT}` } },
    { name: "csp", testMatch: CSP_SPECS, use: { baseURL: `http://localhost:${CSP_PORT}` } },
    { name: "rating", testMatch: "rating.spec.cjs", use: { baseURL: `http://localhost:${RATING_PORT}` } },
  ],
  webServer: [
    {
      command: "bash api/scripts/dev.sh",
      cwd: path.join(__dirname, "..", "..", ".."),
      env: {
        PORT: "8000",
        GCP_PROJECT: "demo-onolys",
        APP_BASE_URL: `http://localhost:${PORT}`,
        CORS_ORIGINS: `http://localhost:${PORT},http://localhost:${CSP_PORT},http://localhost:${RATING_PORT}`,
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
      env: { VITE_RATING_ENABLED: "false" },
      url: `http://localhost:${PORT}`,
      reuseExistingServer: false,
      timeout: 60_000,
    },
    {
      command: `npm run build -- --mode stack --outDir node_modules/.cache/csp-stack-preview --emptyOutDir && npx vite preview --mode stack --outDir node_modules/.cache/csp-stack-preview --port ${CSP_PORT} --strictPort`,
      cwd: path.join(__dirname, "..", ".."),
      env: { VITE_RATING_ENABLED: "false" },
      url: `http://localhost:${CSP_PORT}`,
      reuseExistingServer: false,
      timeout: 180_000,
    },
    {
      command: `npm run dev:local -- --port ${RATING_PORT} --strictPort`,
      cwd: path.join(__dirname, "..", ".."),
      env: { VITE_RATING_ENABLED: "true" },
      url: `http://localhost:${RATING_PORT}`,
      reuseExistingServer: false,
      timeout: 60_000,
    },
  ],
});
