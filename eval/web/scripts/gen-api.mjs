import { execFileSync } from 'node:child_process';
import { readFile, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';
import openapiTS, { astToString } from 'openapi-typescript';

const root = fileURLToPath(new URL('../../../', import.meta.url));
const target = new URL('../src/generated/', import.meta.url);
const schema = JSON.parse(execFileSync('uv', [
  'run', '--no-sync', '--package', 'onolys-eval-backend', 'python', 'eval/backend/tools/gen_contract.py',
], { cwd: root, encoding: 'utf8', env: { ...process.env, LITELLM_LOCAL_MODEL_COST_MAP: 'True' } }));

const header = '// Generated from the eval backend OpenAPI by npm run gen:api.\n';
const metadata = Object.entries(schema['x-eval-web']).map(([name, value]) => (
  `export const ${name} = ${JSON.stringify(value, null, 2)} as const;\n`
)).join('\n');
const declaration = astToString(await openapiTS(schema, {
  defaultNonNullable: false,
  exportType: true,
  transform(schemaObject) {
    if (schemaObject.format === 'binary') return ts.factory.createTypeReferenceNode('File');
  },
}));

let stale = false;
for (const [name, contents] of [['schema.d.ts', declaration], ['metadata.ts', metadata]]) {
  const file = new URL(name, target);
  if (process.argv.includes('--check')) {
    const previous = await readFile(file, 'utf8').catch(error => {
      if (error.code === 'ENOENT') return undefined;
      throw error;
    });
    if (previous !== header + contents) {
      console.error(`${name} is stale. Run npm run gen:api in eval/web.`);
      stale = true;
    }
  } else {
    await writeFile(file, header + contents);
  }
}
if (stale) process.exitCode = 1;
