// Shared ESLint base for onolys/web and eval/web. Each app passes its root (plugins resolve from its own node_modules),
// its ignores, and any app-specific rules or config blocks.
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";

export const RAW_HTML_SELECTOR = "JSXAttribute[name.name='dangerouslySetInnerHTML']";

/**
 * @param {object} options
 * @param {string} options.appRoot Absolute app directory; plugin packages are resolved from it.
 * @param {string[]} [options.ignores] Extra ignore globs (dist, coverage, node_modules are always ignored).
 * @param {string[]} [options.jsdocBaseline] Globs exempt from the JSDoc rule until their existing gaps are filled.
 * @param {Record<string, unknown>} [options.rules] App-specific rules added next to the shared ones.
 * @param {(ctx: { globals: any }) => object[]} [options.extra] Returns app-specific flat-config blocks appended after the base.
 */
export async function baseEslintConfig({
  appRoot,
  ignores = [],
  jsdocBaseline = [],
  rules = {},
  extra = () => [],
}) {
  const require = createRequire(`${appRoot}/`);
  const load = async (name) => import(pathToFileURL(require.resolve(name)).href);
  const js = (await load("@eslint/js")).default;
  const jsdoc = (await load("eslint-plugin-jsdoc")).default;
  const jsxA11y = (await load("eslint-plugin-jsx-a11y")).default;
  const reactHooks = (await load("eslint-plugin-react-hooks")).default;
  const globals = (await load("globals")).default;
  const tseslint = (await load("typescript-eslint")).default;
  return tseslint.config(
    { ignores: ["dist", "coverage", "node_modules", ...ignores] },
    js.configs.recommended,
    ...tseslint.configs.recommended,
    jsxA11y.flatConfigs.recommended,
    reactHooks.configs.flat.recommended,
    {
      languageOptions: { globals: { ...globals.browser, ...globals.node } },
      rules: {
        // No raw HTML injection; text is rendered as React text nodes only.
        "no-restricted-syntax": [
          "error",
          { selector: RAW_HTML_SELECTOR, message: "dangerouslySetInnerHTML is banned. Render text as React children." },
        ],
        ...rules,
      },
    },
    {
      files: ["src/**/*.{ts,tsx}"],
      ignores: ["src/**/*.d.ts", "src/generated/**", ...jsdocBaseline],
      plugins: { jsdoc },
      rules: {
        "jsdoc/require-jsdoc": ["error", {
          require: {
            FunctionDeclaration: false,
            MethodDefinition: true,
            ArrowFunctionExpression: false,
            FunctionExpression: false,
            ClassDeclaration: true,
          },
          contexts: [
            "Program > FunctionDeclaration",
            "ExportNamedDeclaration > FunctionDeclaration",
            "ExportDefaultDeclaration > FunctionDeclaration",
            "Program > VariableDeclaration > VariableDeclarator[init.type=/^(ArrowFunctionExpression|FunctionExpression)$/]",
            "ExportNamedDeclaration > VariableDeclaration > VariableDeclarator[init.type=/^(ArrowFunctionExpression|FunctionExpression)$/]",
          ],
          checkConstructors: false,
          checkGetters: false,
          checkSetters: false,
        }],
      },
    },
    ...extra({ globals }),
  );
}
