// Native Playwright runs the local API, Firebase emulators, and stack-mode web servers.
const { defineConfig } = require("@playwright/test");
const { apiServer, appOrigin, baseConfig, devServer, previewServer } = require("./playwright-stack.cjs");

const PORT = process.env.E2E_PORT || "5173";
const CSP_PORT = process.env.E2E_CSP_PORT || "4173";
const CSP_SPECS = /(csp|visual|interview)\.spec\.cjs$/;

module.exports = defineConfig({
  ...baseConfig,
  use: { ...baseConfig.use, baseURL: appOrigin(PORT) },
  projects: [
    { name: "e2e", testMatch: "*.spec.cjs", testIgnore: [CSP_SPECS], use: { baseURL: appOrigin(PORT) } },
    { name: "csp", testMatch: CSP_SPECS, use: { baseURL: appOrigin(CSP_PORT) } },
  ],
  webServer: [apiServer(PORT, CSP_PORT), devServer(PORT), previewServer(CSP_PORT, "csp")],
});
