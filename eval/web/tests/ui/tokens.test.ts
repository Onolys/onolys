import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import { CHART_COLORS, COMBO_PALETTE } from '@/ui/chart/theme';

const SRC = join(__dirname, '../../src');
const walk = (dir: string): string[] => readdirSync(dir).flatMap(name => {
  const path = join(dir, name);
  return statSync(path).isDirectory() ? (name === 'generated' ? [] : walk(path)) : [path];
});
const files = walk(SRC).filter(f => /\.(css|tsx?)$/.test(f) && !/\.test\.tsx?$/.test(f));
const offenders = (pattern: RegExp, only: RegExp = /\.(css|tsx?)$/) =>
  files.filter(f => only.test(f) && pattern.test(readFileSync(f, 'utf8'))).map(f => f.slice(SRC.length));

describe('design-system tokens', () => {
  it('chart colours are CSS variables, never hex', () => {
    for (const value of [...Object.values(CHART_COLORS), ...COMBO_PALETTE]) expect(value).toMatch(/^var\(--[a-z0-9-]+\)$/);
  });
  it('no hex or rgba colours in stylesheets and components', () => {
    expect(offenders(/#[0-9a-fA-F]{3,8}\b|rgba?\(/, /\.(css|tsx)$/)).toEqual([]);
  });
  it('no private copies of design-system tokens or undefined tokens', () => {
    expect(offenders(/--ui-(good|fair|low|info)\b|--ui-muted-fg|--tone\b|--font-mono|--border-strong/)).toEqual([]);
  });
  it('does not restyle raw form controls or tables globally', () => {
    const css = readFileSync(join(SRC, 'app.css'), 'utf8');
    expect(css).not.toMatch(/^\s*(table|th, td|thead th|caption)\s*\{/m);
    expect(css).not.toMatch(/select\s*\{|button:not/);
  });
});
