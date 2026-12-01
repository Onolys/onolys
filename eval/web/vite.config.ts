import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { resolve } from "node:path";
import { loadEnv } from "vite";
import { defineConfig } from "vitest/config";
import { sharedWebBuild } from "../../onolys/web/config/vite.base";
import { parseConfig } from "./src/config";

export default defineConfig(({ command, mode, isPreview }) => {
  if (!isPreview) parseConfig(loadEnv(mode, import.meta.dirname), command === "serve");
  return {
    plugins: [react(), tailwindcss()],
    ...sharedWebBuild(import.meta.dirname, {
      alias: { "@": resolve(import.meta.dirname, "src"), tests: resolve(import.meta.dirname, "tests") },
    }),
    test: { environment: "node", setupFiles: ["./tests/helpers/testSetup.ts"], include: ["tests/**/*.test.{ts,tsx}"] },
  };
});
