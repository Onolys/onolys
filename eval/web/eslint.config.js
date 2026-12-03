import { baseEslintConfig } from "../../onolys/web/config/eslint.base.js";

export default await baseEslintConfig({
  appRoot: import.meta.dirname,
  jsdocBaseline: [
    // V1
    "src/compare/**",
    // V2
    "src/history/**",
    "src/new-run/**",
    "src/run/**",
    "src/ui/**",
    "src/{ErrorBoundary,JsonViewer,Root}.tsx",
    "src/{api,canonicalHost,config,constants,queries}.ts",
  ],
  rules: {
    "jsx-a11y/label-has-associated-control": ["error", { controlComponents: ["Input", "Textarea", "Select", "Checkbox"] }],
    "@typescript-eslint/no-unused-vars": ["error", { argsIgnorePattern: "^_" }],
  },
});
