import type { DaemonInfo } from './rpc';

/** The menu-bar icon's state (idle, working, paused), each with its own icon. */
export type TrayState = 'idle' | 'working' | 'paused';

/**
 * What the shell gives the page: the Workflow Integration plugin's preload (panel/plugin/preload.js) in
 * Resolve, or the menu-bar app's commands (panel/src-tauri, via src/api/tauriHost.ts).
 */
export interface CaHost {
  daemonInfo(): Promise<{ ok: true; url: string; token: string; version?: string } | { ok: false; error: string }>;
  resolveStatus(): Promise<unknown>;
  chooseFolder?(defaultPath?: string): Promise<string | null>;
  chooseFile?(defaultPath?: string): Promise<string | null>;
  /** Which shell: Resolve's Workflow Integration plugin, or the menu-bar app (M7.2). */
  kind?: 'resolve' | 'menubar';
  /** menu-bar app only: open a file in its default app, open the full window, quit */
  openPath?(path: string): Promise<void>;
  openWindow?(tab?: string): Promise<void>;
  quit?(): Promise<void>;
  /** menu-bar app only: the tray icon follows the engine */
  setStatus?(state: TrayState): Promise<void>;
  /** menu-bar app only: size the popover to its content (CSS pixels; the shell clamps it) */
  fitHeight?(height: number): Promise<void>;
  /** Resolve plugin: the path of a file dropped on the page (Electron's webUtils), or '' if unknown */
  pathForFile?(file: File): string;
  /** menu-bar app: files dragged over or dropped on the window, at CSS-pixel `x`, `y` (Tauri gives
   *  these instead of HTML drop events). Returns the unsubscribe. */
  onFileDrop?(cb: (e: FileDrop) => void): () => void;
}

export interface FileDrop {
  type: 'over' | 'drop' | 'leave';
  paths: string[];
  x: number;
  y: number;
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
