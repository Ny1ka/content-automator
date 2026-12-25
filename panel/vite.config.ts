import react from '@vitejs/plugin-react';
import { readFileSync } from 'node:fs';
import type { IncomingMessage, ServerResponse } from 'node:http';
import { homedir } from 'node:os';
import { join } from 'node:path';
import type { Plugin } from 'vite';
import { defineConfig } from 'vitest/config';

// The Workflow Integration plugin loads dist/index.html from file://. Module scripts need CORS, which
// file:// can't satisfy, so the build is one classic, deferred IIFE script.
function classicScript(): Plugin {
  return {
    name: 'ca-classic-script',
    apply: 'build',
    enforce: 'post',
    transformIndexHtml(html) {
      return html.replace(/<script type="module" crossorigin src=/g, '<script defer src=').replace(/ crossorigin(?=[ >])/g, '');
    },
  };
}

// Dev and preview only: tells the panel where the engine daemon listens, as the plugin's main process
// does inside Resolve. Same-origin JSON (no CORS headers), on a server bound to localhost.
function daemonInfo(): Plugin {
  const handler = (req: IncomingMessage, res: ServerResponse, next: () => void) => {
    if (!req.url?.endsWith('/__ca/daemon')) return next();
    const dir = process.env.CA_DATA_DIR || join(homedir(), 'Library', 'Application Support', 'content-automator');
    res.setHeader('Cache-Control', 'no-store');
    try {
      const info = JSON.parse(readFileSync(join(dir, 'daemon.json'), 'utf8')) as { port: number; token: string; pid: number };
      process.kill(info.pid, 0);
      res.setHeader('Content-Type', 'application/json');
      res.end(JSON.stringify({ url: `ws://127.0.0.1:${info.port}`, token: info.token }));
    } catch {
      res.statusCode = 404;
      res.end('{}');
    }
  };
  return {
    name: 'ca-daemon-info',
    configureServer: (server) => void server.middlewares.use(handler),
    configurePreviewServer: (server) => void server.middlewares.use(handler),
  };
}

export default defineConfig({
  base: './',
  plugins: [react(), classicScript(), daemonInfo()],
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    target: 'chrome120',
    modulePreload: false,
    rollupOptions: { output: { format: 'iife', inlineDynamicImports: true } },
  },
  server: { port: 5178, strictPort: true },
  preview: { port: 5179, strictPort: true },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['tests/setup.ts'],
    include: ['src/**/*.test.{ts,tsx}', 'tests/**/*.test.ts'],
    css: false,
  },
});
