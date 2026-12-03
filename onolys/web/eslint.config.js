import { baseEslintConfig } from "./config/eslint.base.js";

export default await baseEslintConfig({
  appRoot: import.meta.dirname,
  ignores: ["src/api/schema.d.ts", "src/api/report.d.ts"],
  jsdocBaseline: [
    // W1
    "src/design-system/**",
    // W2
    "src/api/**",
    "src/app/**",
    "src/features/**",
    "src/{config,constants}.ts",
  ],
  extra: ({ globals }) => [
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
      // Single reader of GET /usage: everything else goes through useUsage().
      files: ["src/**/*.{ts,tsx}"],
      ignores: ["src/features/usage/useUsage.ts"],
      rules: {
        "no-restricted-syntax": [
          "error",
          {
            selector: "CallExpression[callee.property.name='GET'][arguments.0.value='/usage']",
            message: "Read usage through useUsage(); it is the only GET /usage consumer.",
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
  ],
});
