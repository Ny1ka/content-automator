// Assemble build/com.contentautomator.panel/: the Vite build (dist/) plus the Electron plugin shell (plugin/).
import { cpSync, existsSync, mkdirSync, rmSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const out = resolve(root, 'build', 'com.contentautomator.panel');
if (!existsSync(resolve(root, 'dist', 'index.html'))) throw new Error('run `pnpm build` first');
rmSync(out, { recursive: true, force: true });
mkdirSync(out, { recursive: true });
cpSync(resolve(root, 'dist'), out, { recursive: true });
cpSync(resolve(root, 'plugin'), out, { recursive: true });
console.log(`packaged: ${out}\ninstall: ${out}/install.sh (asks for your password; restart Resolve after)`);
