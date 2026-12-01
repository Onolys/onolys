// Shared Vite wiring for onolys/web and eval/web: one copy of the shared libraries, the shared design-system alias,
// dev-server access to the shared folder, and the pre-paint theme script. Apps pass their own plugins, root and aliases.
import { copyFileSync, mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const configDir = dirname(fileURLToPath(import.meta.url));
/** The shared design-system folder (owned by onolys/web, consumed by eval/web). */
export const DESIGN_SYSTEM_DIR = resolve(configDir, "../src/design-system");
/** Repo root: the dev server may serve the shared folder from outside an app root. */
const REPO_ROOT = resolve(configDir, "../../..");

/** One copy of each library, including the ones the shared design-system folder imports. */
export const DEDUPED_LIBRARIES = [
  "react", "react-dom", "react-router", "@tanstack/react-query", "firebase", "radix-ui", "lucide-react",
  "class-variance-authority", "clsx", "tailwind-merge",
];

/** index.html loads /theme-init.js: copy the one shared script into the app's git-ignored `public/` copy. */
export function copyThemeInit(appRoot: string): void {
  const publicDir = resolve(appRoot, "public");
  mkdirSync(publicDir, { recursive: true });
  copyFileSync(resolve(DESIGN_SYSTEM_DIR, "theme-init.js"), resolve(publicDir, "theme-init.js"));
}

/** Shared parts of an app's Vite config: `resolve` and `server`. Apps add plugins, define, preview and test. */
export function sharedWebBuild(appRoot: string, options: { alias?: Record<string, string> } = {}) {
  copyThemeInit(appRoot);
  return {
    resolve: { alias: { "@ds": DESIGN_SYSTEM_DIR, ...options.alias }, dedupe: DEDUPED_LIBRARIES },
    server: { fs: { allow: [REPO_ROOT] } },
  };
}
