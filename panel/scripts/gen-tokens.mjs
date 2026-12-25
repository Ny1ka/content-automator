// Generate src/styles/tokens.css from design/system/tokens.json (the single source of truth).
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const src = resolve(here, '../../design/system/tokens.json');
const out = resolve(here, '../src/styles/tokens.css');
const t = JSON.parse(readFileSync(src, 'utf8'));

const themes = t.color.themes.map((th) => th.id);
const lines = [`/* Generated from design/system/tokens.json by scripts/gen-tokens.mjs. Do not edit. */`];
for (const theme of themes) {
  const sel = theme === 'dark' ? ':root, [data-theme="dark"]' : `[data-theme="${theme}"]`;
  lines.push(`${sel} {`);
  for (const tok of t.color.tokens) lines.push(`  --${tok.name}: ${tok.value[theme]};`);
  for (const tok of t.shadow.tokens) lines.push(`  --${tok.name}: ${tok.value[theme]};`);
  lines.push('}');
}
lines.push(':root {');
for (const group of ['spacing', 'radius', 'size', 'timing']) {
  for (const tok of t[group].tokens) lines.push(`  --${tok.name}: ${tok.value};`);
}
lines.push(`  --font-sans: ${t.type.families.sans};`);
lines.push(`  --font-mono: ${t.type.families.mono};`);
lines.push('}');
for (const group of t.type.groups) {
  for (const s of group.styles) {
    const fam = s.family || group.family;
    const decl = [
      `font-family: var(--font-${fam})`,
      `font-size: ${s.fontSize}`,
      `line-height: ${s.lineHeight}`,
      `font-weight: ${s.fontWeight}`,
    ];
    if (s.letterSpacing) decl.push(`letter-spacing: ${s.letterSpacing}`);
    if (s.tabular || fam === 'mono' || s.name === 'display') decl.push('font-variant-numeric: tabular-nums');
    lines.push(`.${s.name} { ${decl.join('; ')}; }`);
  }
}
mkdirSync(dirname(out), { recursive: true });
writeFileSync(out, lines.join('\n') + '\n');
console.log(`tokens.css: ${t.color.tokens.length} colors x ${themes.length} themes`);
