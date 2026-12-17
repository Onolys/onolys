const path = require("node:path");

const webDir = path.resolve(__dirname, "../..");
const appOrigin = (port) => `http://localhost:${port}`; // API CORS expects localhost.

const FIREFOX_MEDIA_PREFS = {
  "media.navigator.streams.fake": true,
  "media.navigator.permission.disabled": true,
  "media.autoplay.default": 0,
};

const baseConfig = {
  testDir: __dirname,
  outputDir: path.join(__dirname, "test-results"), // Vite ignores writes inside test-results.
  fullyParallel: true, // Each test has its own context and fresh emulator user.
  forbidOnly: !!process.env.CI,
  retries: 0,
  workers: process.env.CI ? 3 : 4,
  timeout: 90_000,
  expect: { timeout: 8_000 },
  reporter: process.env.CI ? "github" : [["list"]],
  use: {
    browserName: process.env.E2E_BROWSER || "chromium",
    deviceScaleFactor: 1,
    viewport: { width: 1280, height: 720 },
    trace: "off",
    // Headless Firefox needs fake media and open autoplay for the interview's AudioContext and microphone check.
    launchOptions: process.env.E2E_BROWSER === "firefox" ? { firefoxUserPrefs: FIREFOX_MEDIA_PREFS } : {},
  },
};

function apiServer(port, ...otherPorts) {
  return {
    command: "bash api/scripts/dev.sh",
    cwd: path.dirname(webDir),
    env: {
      PORT: "8000",
      GCP_PROJECT: "demo-onolys",
      APP_BASE_URL: appOrigin(port),
      CORS_ORIGINS: [port, ...otherPorts].map(appOrigin).join(","),
      FIRESTORE_EMULATOR_HOST: "127.0.0.1:8080",
      FIREBASE_AUTH_EMULATOR_HOST: "127.0.0.1:9099",
    },
    url: "http://127.0.0.1:8000/v1/healthz",
    reuseExistingServer: false,
    // Let Firebase CLI stop its Java child before Playwright kills the server group.
    gracefulShutdown: { signal: "SIGTERM", timeout: 10_000 },
    timeout: 120_000,
  };
}

function devServer(port) {
  return {
    command: `npm run dev:local -- --port ${port} --strictPort`,
    cwd: webDir,
    env: { VITE_GA_MEASUREMENT_ID: "" },
    url: appOrigin(port),
    reuseExistingServer: false,
    timeout: 60_000,
  };
}

/** Diagnostic (E2E_REACT_DEV=1): an unminified development React build, so errors keep their full message and component stack. */
const reactDev = process.env.E2E_REACT_DEV === "1";

function previewServer(port, name, measurementId = "") {
  const outDir = `node_modules/.cache/${name}-stack-preview`;
  return {
    command: `npm run build -- --mode stack --outDir ${outDir} --emptyOutDir${reactDev ? " --minify false" : ""} && npx vite preview --mode stack --outDir ${outDir} --port ${port} --strictPort`,
    cwd: webDir,
    env: { VITE_GA_MEASUREMENT_ID: measurementId, ...(reactDev ? { NODE_ENV: "development" } : {}) },
    url: appOrigin(port),
    reuseExistingServer: false,
    timeout: 180_000,
  };
}

module.exports = { apiServer, appOrigin, baseConfig, devServer, previewServer, reactDev };
