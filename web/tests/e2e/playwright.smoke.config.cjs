// A bounded PR selection (specs tagged @smoke); retain both servers because production CSP is a required sentinel.
const config = require("./playwright.config.cjs");
module.exports = { ...config, grep: /@smoke/ };
