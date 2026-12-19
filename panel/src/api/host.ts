import type { DaemonInfo } from './rpc';

/** What the Workflow Integration plugin's preload exposes (panel/plugin/preload.js). */
export interface CaHost {
  daemonInfo(): Promise<{ ok: true; url: string; token: string; version?: string } | { ok: false; error: string }>;
  resolveStatus(): Promise<unknown>;
  chooseFolder?(defaultPath?: string): Promise<string | null>;
  chooseFile?(defaultPath?: string): Promise<string | null>;
}

declare global {
  interface Window {
    caHost?: CaHost;
  }
}

export function host(): CaHost | undefined {
  return typeof window === 'undefined' ? undefined : window.caHost;
}

/**
 * Where the daemon is. Inside Resolve the plugin's main process reads daemon.json; in `pnpm dev` /
 * `pnpm preview` a dev-only middleware serves it at ./__ca/daemon (vite.config.ts).
 */
export async function discoverDaemon(): Promise<DaemonInfo | null> {
  const h = host();
  if (h) {
    const r = await h.daemonInfo();
    return r.ok ? { url: r.url, token: r.token } : null;
  }
  if (location.protocol === 'file:') return null;
  const res = await fetch('./__ca/daemon', { cache: 'no-store' });
  if (!res.ok) return null;
  const body = (await res.json()) as { url?: string; token?: string };
  return body.url && body.token ? { url: body.url, token: body.token } : null;
}
