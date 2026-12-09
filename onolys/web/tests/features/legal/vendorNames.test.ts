// @vitest-environment node
import { readFileSync } from "node:fs";
import { relative, resolve } from "node:path";
import { expect, it } from "vitest";
import { runtimeSourceFiles } from "../../helpers/privacy-scan";

const webSource = resolve(import.meta.dirname, "../../../src");
const legalSource = resolve(webSource, "features/legal");
const apiSource = resolve(webSource, "../../api/src/onolys_api");
const aiVendors = /\b(?:claude|anthropic|gemini|openai|gpt|sonnet|chirp|vertex)\b/gi;
const cloudVendors = /\b(?:google\s+cloud|firebase)\b/gi;

function webMentions(directory: string, names: RegExp) {
  return runtimeSourceFiles(directory).flatMap((file) => {
    const source = readFileSync(file, "utf8");
    return Array.from(source.matchAll(names), (match) => ({
      file: relative(webSource, file),
      line: source.slice(0, match.index).split("\n").length,
      name: match[0],
    }));
  });
}

it("keeps AI vendor and model names out of the web source", () => {
  expect(webMentions(webSource, aiVendors)).toEqual([]);
});

it("keeps cloud vendor names out of the legal pages", () => {
  expect(webMentions(legalSource, cloudVendors)).toEqual([]);
});

it("keeps AI vendor and model names out of public API message tables", () => {
  const tables = [
    { path: "utils/error_codes.py", name: "ErrorCode", pattern: /^class ErrorCode\(Enum\):\n([\s\S]*?)^\S/m },
    { path: "utils/errors.py", name: "STATUS_TEXT", pattern: /^STATUS_TEXT(?:\s*:[^=\n]+)?\s*=\s*\{([\s\S]*?)^\}/m },
  ];
  for (const { path, name, pattern } of tables) {
    const source = readFileSync(resolve(apiSource, path), "utf8");
    const table = source.match(pattern);
    expect(table, `${path} must define ${name}`).not.toBeNull();
    expect(table?.[1].match(aiVendors), `${path} ${name}`).toBeNull();
  }
});
