import { baseEslintConfig } from "../../onolys/web/config/eslint.base.js";

export default await baseEslintConfig({
  appRoot: import.meta.dirname,
  rules: {
    "jsx-a11y/label-has-associated-control": ["error", { controlComponents: ["Input", "Textarea", "Select", "Checkbox"] }],
    "@typescript-eslint/no-unused-vars": ["error", { argsIgnorePattern: "^_" }],
  },
});
