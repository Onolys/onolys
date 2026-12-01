import { readdirSync, readFileSync } from "node:fs";
import { dirname, join, relative, resolve } from "node:path";
import { ESLint } from "eslint";
import { describe, expect, it } from "vitest";

const root = resolve(import.meta.dirname, "../..");
const eslint = new ESLint({ cwd: root });

async function messages(file: string, code: string) {
  const [result] = await eslint.lintText(code, { filePath: resolve(root, file) });
  return result.messages.filter((m) => m.ruleId === "no-restricted-imports");
}

describe("design-system import boundary", () => {
  it.each([
    ["alias @/", 'import { x } from "@/features/foo";'],
    ["app layer", 'import { x } from "../../app/App";'],
    ["api layer", 'import { x } from "../../api/useApiClient";'],
    ["features layer", 'import { x } from "../../features/session/Foo";'],
  ])("rejects %s", async (_name, code) => {
    expect((await messages("src/design-system/ui/bad.ts", `${code}\nexport { x };\n`)).length).toBeGreaterThan(0);
  });

  it("allows relative imports inside the folder and outside src/design-system", async () => {
    expect(await messages("src/design-system/ui/ok.ts", 'import { cn } from "../lib/cn";\nexport { cn };\n')).toEqual([]);
    expect(await messages("src/features/ok.ts", 'import { x } from "@/api/useApiClient";\nexport { x };\n')).toEqual([]);
  });
});

const dsRoot = resolve(root, "src/design-system");

// Returns one message per import/@import/url() that leaves dsRoot (relative) or uses the product "@/" alias.
export function boundaryViolations(file: string, code: string): string[] {
  const specs = new Set<string>();
  const patterns = [
    /\b(?:import|export)\b[^"'`;]*?\bfrom\s*["']([^"']+)["']/g,
    /\bimport\s*["']([^"']+)["']/g,
    /\bimport\s*\(\s*["']([^"']+)["']\s*\)/g,
    /@import\s+(?:url\(\s*)?["']([^"']+)["']/g,
    /\burl\(\s*["']?([^"')\s]+)["']?\s*\)/g,
  ];
  for (const re of patterns) for (const m of code.matchAll(re)) specs.add(m[1]);
  const bad: string[] = [];
  for (const spec of specs) {
    if (spec.startsWith("@/")) bad.push(`${file}: "${spec}" uses the product @/ alias`);
    else if (spec.startsWith(".")) {
      const target = resolve(dirname(file), spec);
      if (relative(dsRoot, target).startsWith("..")) bad.push(`${file}: "${spec}" resolves outside design-system`);
    }
  }
  return bad;
}

function walk(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? walk(join(dir, e.name)) : [join(dir, e.name)]));
}

describe("design-system resolves nothing outside itself", () => {
  it("checker flags escapes from a nested file", () => {
    const f = join(dsRoot, "ui/x.tsx");
    expect(boundaryViolations(f, 'import { c } from "../../config";')).toHaveLength(1);
    expect(boundaryViolations(f, 'import { c } from "../../constants";')).toHaveLength(1);
    expect(boundaryViolations(f, 'import("../../main");')).toHaveLength(1);
    expect(boundaryViolations(f, 'import { x } from "@/features/a";')).toHaveLength(1);
    expect(boundaryViolations(join(dsRoot, "styles/t.css"), '@import "../../styles/app.css";\n.a{background:url("../../../x.png")}')).toHaveLength(2);
  });

  it("checker allows imports inside the folder and bare packages", () => {
    const f = join(dsRoot, "ui/x.tsx");
    expect(boundaryViolations(f, 'import a from "../lib/cn";\nimport r from "react";\nimport "./y.css";')).toEqual([]);
    expect(boundaryViolations(join(dsRoot, "auth/pages/P.tsx"), 'import { A } from "../../constants";')).toEqual([]);
  });

  it("every file under src/design-system stays inside it", () => {
    const files = walk(dsRoot).filter((f) => /\.(tsx?|js|css)$/.test(f));
    expect(files.length).toBeGreaterThan(0);
    expect(files.flatMap((f) => boundaryViolations(f, readFileSync(f, "utf8")))).toEqual([]);
  });
});
