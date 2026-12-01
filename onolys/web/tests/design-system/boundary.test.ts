import { resolve } from "node:path";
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
