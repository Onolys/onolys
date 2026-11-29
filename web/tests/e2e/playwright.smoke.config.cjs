// PR smoke uses the same real stack and tagged cases, bounded to two CI workers.
const config = require("./playwright.config.cjs");
module.exports = { ...config, workers: process.env.CI ? 2 : config.workers, grep: /@smoke/ };
