import { resolve } from "node:path";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { loadEnv } from "vite";
import { configDefaults, defineConfig } from "vitest/config";
import { sharedWebBuild } from "./config/vite.base";
import { cspOf, readHosting } from "./tests/helpers/csp";

/** Preview the hosting CSP; local builds add only their loopback emulator/API connections. */
function prodCspHeader(mode: string): string {
  const entry = readHosting().find((h) => h.target === "app");
  if (!entry) throw new Error("firebase.json has no `app` hosting entry");
  const csp = cspOf(entry);
  if (mode === "stack") {
    csp["frame-src"] = [...(csp["frame-src"] ?? []), "http://127.0.0.1:9099"];
    csp["connect-src"] = [...(csp["connect-src"] ?? []),
      "http://127.0.0.1:8000", "ws://127.0.0.1:8000", "http://127.0.0.1:8080", "http://127.0.0.1:9099"];
  }
  return Object.entries(csp)
    .map(([name, sources]) => [name, ...sources].join(" "))
    .join("; ");
}

/** Read one plain mailbox address that is safe to use directly in a mailto link. */
function publicContactEmail(mode: string): string {
  const email = loadEnv(mode, import.meta.dirname, "VITE_CONTACT_EMAIL").VITE_CONTACT_EMAIL?.trim() ?? "";
  const mailbox = /^[a-z0-9_+-]+(?:\.[a-z0-9_+-]+)*@(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$/i;
  const offline = mode === "stack" || mode === "test";
  const reservedDomain = /\.(?:test|example|invalid|localhost)$/i;
  if (!mailbox.test(email) || (!offline && reservedDomain.test(email))) {
    throw new Error("VITE_CONTACT_EMAIL must be set to a public support email address");
  }
  return email;
}

export default defineConfig(({ mode, isPreview }) => {
  const contactEmail = isPreview === true ? undefined : publicContactEmail(mode);
  return {
    plugins: [react(), tailwindcss()],
    // Build id for `X-Client-Version`: an explicit VITE_BUILD_SHA wins, else CI's GITHUB_SHA
    // (so no workflow needs an env edit), else `dev`.
    define: {
      ...(contactEmail ? { "import.meta.env.VITE_CONTACT_EMAIL": JSON.stringify(contactEmail) } : {}),
      "import.meta.env.VITE_BUILD_SHA": JSON.stringify(
        (process.env.VITE_BUILD_SHA || process.env.GITHUB_SHA || "dev").slice(0, 12),
      ),
    },
    // `vite preview` only: the dev server has no CSP, so the e2e `csp` project builds and previews with the prod header.
    preview: { headers: { "Content-Security-Policy": prodCspHeader(mode) } },
    ...sharedWebBuild(import.meta.dirname, {
      alias: { "@": resolve(import.meta.dirname, "src"), tests: resolve(import.meta.dirname, "tests") },
    }),
    test: {
      coverage: { enabled: process.env.WEB_TEST_COVERAGE === "1", reporter: ["text-summary"] },
      environment: "jsdom",
      setupFiles: ["./tests/helpers/setup.ts"],
      globals: false,
      include: ["tests/**/*.test.{ts,tsx}"],
      exclude: [...configDefaults.exclude, "tests/e2e/**"],
    },
  };
});
