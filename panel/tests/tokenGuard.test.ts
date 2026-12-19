// Token guard (§7.10): components never paste raw hex colors or pixel sizes that a token already names.
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join, relative, resolve } from 'node:path';

const root = resolve(__dirname, '..');
const tokens = JSON.parse(readFileSync(resolve(root, '../design/system/tokens.json'), 'utf8'));
const px = (group: string) => new Set<number>(tokens[group].tokens.map((t: { value: string }) => parseFloat(t.value)));
const SPACE = px('spacing');
const RADIUS = px('radius');
const SIZE = new Set([...px('size')].filter((v) => v < 100)); // control heights, lane height

// Which token family a property's pixel values belong to.
const FAMILY: Array<[RegExp, Set<number>, string]> = [
  [/^(gap|row-gap|column-gap|padding(-\w+)?|margin(-\w+)?|inset|top|right|bottom|left)$/, SPACE, 'space-*'],
  [/^(height|min-height|max-height|width|min-width|max-width)$/, SIZE, 'control-* / lane-h'],
  [/^border(-\w+)*-radius$/, RADIUS, 'radius-*'],
];

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((n) => {
    const p = join(dir, n);
    if (statSync(p).isDirectory()) return files(p);
    return /\.(tsx|ts|css)$/.test(n) && !n.endsWith('.test.tsx') && !n.endsWith('.test.ts') ? [p] : [];
  });
}

const sources = files(join(root, 'src')).filter((f) => !f.endsWith(join('styles', 'tokens.css')));

it('scans the panel sources', () => {
  expect(sources.length).toBeGreaterThan(20);
});

it('has no raw hex colors', () => {
  const bad: string[] = [];
  for (const f of sources) {
    readFileSync(f, 'utf8')
      .split('\n')
      .forEach((line, i) => {
        if (/#[0-9a-fA-F]{3,8}\b/.test(line.replace(/&#\d+;/g, '').replace(/['"`]#\/[^'"`]*['"`]/g, ''))) {
          bad.push(`${relative(root, f)}:${i + 1}: ${line.trim()}`);
        }
      });
  }
  expect(bad).toEqual([]);
});

it('uses tokens instead of token-valued pixel sizes', () => {
  const bad: string[] = [];
  const decl = /([a-z-]+)\s*:\s*([^;{}]+)/g;
  for (const f of sources.filter((s) => s.endsWith('.css'))) {
    const css = readFileSync(f, 'utf8');
    for (const m of css.matchAll(decl)) {
      const prop = m[1]!;
      const fam = FAMILY.find(([re]) => re.test(prop));
      if (!fam) continue;
      for (const v of m[2]!.matchAll(/(-?\d*\.?\d+)px/g)) {
        const n = Math.abs(parseFloat(v[1]!));
        if (n > 0 && fam[1].has(n)) bad.push(`${relative(root, f)}: ${prop}: ${m[2]!.trim()} (use var(--${fam[2]}))`);
      }
    }
  }
  expect(bad).toEqual([]);
});

it('catches a violation (self-test)', () => {
  const css = '.x { gap: 8px; height: 28px; border-radius: 6px; color: #fff; }';
  const hits = [...css.matchAll(/([a-z-]+)\s*:\s*([^;{}]+)/g)].filter(([, p, v]) => {
    const fam = FAMILY.find(([re]) => re.test(p!));
    return fam && [...v!.matchAll(/(\d+)px/g)].some((x) => fam[1].has(Number(x[1])));
  });
  expect(hits.map((h) => h[1])).toEqual(['gap', 'height', 'border-radius']);
});
