import js from "@eslint/js";
import jsxA11y from "eslint-plugin-jsx-a11y";
import reactHooks from "eslint-plugin-react-hooks";
import globals from "globals";
import tseslint from "typescript-eslint";

export default tseslint.config(
  { ignores: ["dist", "coverage", "node_modules", "src/api/schema.d.ts", "src/api/report.d.ts"] },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  jsxA11y.flatConfigs.recommended,
  reactHooks.configs.flat.recommended,
  {
    languageOptions: { globals: { ...globals.browser, ...globals.node } },
    rules: {
      // No raw HTML injection; report text is rendered as text nodes only.
      "no-restricted-syntax": [
        "error",
        {
          selector: "JSXAttribute[name.name='dangerouslySetInnerHTML']",
          message: "dangerouslySetInnerHTML is banned. Render text as React children.",
        },
      ],
    },
  },
  {
    // The design-system folder is shared with eval/web (no `@/` there): it imports only itself, by relative path.
    files: ["src/design-system/**/*.{ts,tsx}"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          patterns: [
            { regex: "^@/", message: "design-system files use relative imports only (eval/web has no `@/`)." },
            {
              regex: "^(\\.\\./)+(features|app|api)(/|$)",
              message: "design-system must not import features/, app/ or api/ (including features/app/api).",
            },
          ],
        },
      ],
    },
  },
  {
    // Playwright e2e specs are CommonJS (.cjs) run by node.
    files: ["tests/e2e/**/*.cjs"],
    languageOptions: { sourceType: "commonjs", globals: globals.node },
    rules: { "@typescript-eslint/no-require-imports": "off" },
  },
);
