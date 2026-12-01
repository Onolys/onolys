import { copyFileSync, mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// index.html loads /theme-init.js: the one pre-paint theme script, copied from the shared folder (git-ignored copy in public/).
const publicDir = fileURLToPath(new URL("./public", import.meta.url));
mkdirSync(publicDir, { recursive: true });
copyFileSync(fileURLToPath(new URL("../../onolys/web/src/design-system/theme-init.js", import.meta.url)), `${publicDir}/theme-init.js`);

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { "@ds": fileURLToPath(new URL("../../onolys/web/src/design-system", import.meta.url)) },
    // One copy of each shared library, including the ones the shared design-system folder imports.
    dedupe: ["react", "react-dom", "react-router", "@tanstack/react-query", "firebase", "radix-ui", "lucide-react", "class-variance-authority", "clsx", "tailwind-merge", "openapi-fetch"],
  },
  // The shared folder lives outside eval/web (repo root: onolys/web/src/design-system).
  server: { fs: { allow: [fileURLToPath(new URL("../..", import.meta.url))] } },
  test: { environment: "node", setupFiles: ["./src/testSetup.ts"] },
});
