import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { loadEnv } from "vite";
import { defineConfig } from "vitest/config";
import { sharedWebBuild } from "../../onolys/web/config/vite.base";
import { parseConfig } from "./src/config";

export default defineConfig(({ command, mode, isPreview }) => {
  if (!isPreview) parseConfig(loadEnv(mode, import.meta.dirname), command === "serve");
  return {
    plugins: [react(), tailwindcss()],
    ...sharedWebBuild(import.meta.dirname),
    test: { environment: "node", setupFiles: ["./src/testSetup.ts"] },
  };
});
