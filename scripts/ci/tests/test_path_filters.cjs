#!/usr/bin/env node
// Case-table test for .github/path-filters.yml (PRD 04 R4.1).
// Matches like dorny/paths-filter: micromatch.isMatch(file, patterns, {dot: true}); a flag is
// true when any changed file matches. Run: npm ci --prefix scripts/ci && npm --prefix scripts/ci run test:path-filters
'use strict';
const fs = require('fs');
const path = require('path');
const micromatch = require('micromatch');
const yaml = require('js-yaml');

const root = path.resolve(__dirname, '..', '..', '..');
const filters = yaml.load(fs.readFileSync(path.join(root, '.github', 'path-filters.yml'), 'utf8'));
const cases = JSON.parse(fs.readFileSync(path.join(__dirname, 'path_filters_cases.json'), 'utf8'));

// dorny flattens nested lists (YAML anchors) and ignores non-array anchor-only keys' usage;
// keys whose value is a list are filters.
const flatten = (v) => (Array.isArray(v) ? v.flatMap(flatten) : [v]);
const flags = Object.fromEntries(
  Object.entries(filters).filter(([, v]) => Array.isArray(v)).map(([k, v]) => [k, flatten(v)]),
);
const AREAS = ['prod', 'eval', 'docs'];
for (const a of AREAS) if (!flags[a]) throw new Error(`filter file lacks area flag '${a}'`);

const evalFlag = (files, name) =>
  files.some((f) => micromatch.isMatch(f, flags[name], { dot: true }));

let failures = 0;
for (const c of cases) {
  for (const a of AREAS) {
    if (!(a in c.expect)) {
      console.error(`BAD CASE ${c.name}: expect must list '${a}'`);
      failures++;
    }
  }
  for (const [flag, want] of Object.entries(c.expect)) {
    if (!flags[flag]) {
      console.error(`FAIL ${c.name}: unknown flag '${flag}'`);
      failures++;
      continue;
    }
    const got = evalFlag(c.files, flag);
    if (got !== want) {
      console.error(`FAIL ${c.name}: ${flag} expected ${want} got ${got} for ${JSON.stringify(c.files)}`);
      failures++;
    }
  }
}
if (failures) {
  console.error(`${failures} failure(s) across ${cases.length} cases`);
  process.exit(1);
}
console.log(`ok: ${cases.length} cases, flags: ${Object.keys(flags).join(', ')}`);
