import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";
import { sharedWebBuild } from "../../onolys/web/config/vite.base";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  ...sharedWebBuild(import.meta.dirname),
  test: { environment: "node", setupFiles: ["./src/testSetup.ts"] },
});
