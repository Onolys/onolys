import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { load } from "js-yaml";
import { loadEnv } from "vite";
import { defineConfig } from "vitest/config";
import { sharedWebBuild } from "../../onolys/web/config/vite.base";
import { parseConfig } from "./src/config";

const modelCatalog = load(readFileSync(resolve(import.meta.dirname, '../../onolys/infra/models.yaml'), 'utf8')) as {
  models: Record<string, { label: string }>;
};
// Expose only the display labels that History needs.
const modelLabels = Object.fromEntries(Object.entries(modelCatalog.models).map(([id, model]) => [id, model.label]));

export default defineConfig(({ command, mode, isPreview }) => {
  if (!isPreview) parseConfig(loadEnv(mode, import.meta.dirname), command === "serve");
  return {
    plugins: [react(), tailwindcss()],
    define: { __EVAL_MODEL_LABELS__: JSON.stringify(modelLabels) },
    ...sharedWebBuild(import.meta.dirname, {
      alias: { "@": resolve(import.meta.dirname, "src"), tests: resolve(import.meta.dirname, "tests") },
    }),
    test: { environment: "node", setupFiles: ["./tests/helpers/testSetup.ts"], include: ["tests/**/*.test.{ts,tsx}"] },
  };
});
