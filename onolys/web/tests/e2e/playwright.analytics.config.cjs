const { defineConfig } = require("@playwright/test");
const { GA_ID } = require("./analytics-helpers.cjs");
const { apiServer, appOrigin, baseConfig, previewServer } = require("./playwright-stack.cjs");

const PORT = "4174";

module.exports = defineConfig({
  ...baseConfig,
  use: { ...baseConfig.use, baseURL: appOrigin(PORT), browserName: "chromium", serviceWorkers: "block" },
  projects: [{ name: "analytics", testMatch: "**/analytics.e2e.cjs" }],
  webServer: [apiServer(PORT), previewServer(PORT, "analytics", GA_ID)],
});
