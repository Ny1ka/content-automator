import type { DaemonInfo } from './rpc';

/** The menu-bar icon's state (idle, working, paused), each with its own icon. */
export type TrayState = 'idle' | 'working' | 'paused';

/** How the panel sits on screen (panel/src-tauri/src/shell.rs). */
export interface ShellState {
  mode: 'attached' | 'free';
  minimized: boolean;
  width: number;
}

/**
 * What the shell gives the page: the Workflow Integration plugin's preload (panel/plugin/preload.js) in
 * Resolve, or the Mac app's commands (panel/src-tauri, via src/api/tauriHost.ts).
 */
export interface CaHost {
  daemonInfo(): Promise<{ ok: true; url: string; token: string; version?: string } | { ok: false; error: string }>;
  resolveStatus(): Promise<unknown>;
  chooseFolder?(defaultPath?: string): Promise<string | null>;
  chooseFile?(defaultPath?: string): Promise<string | null>;
  /** Videos and folders, any number, in one dialog */
  chooseFootage?(defaultPath?: string): Promise<string[]>;
  /** Which shell: Resolve's Workflow Integration plugin, or the menu-bar app (M7.2). */
  kind?: 'resolve' | 'menubar';
  /** Mac app only: open a file in its default app, open the panel, quit */
  openPath?(path: string): Promise<void>;
  /** Where the page can play a video file from. Only media files, one at a time. */
  videoUrl?(path: string): Promise<string>;
  /** Whether the shell can show notifications that open a chat. `ask`: ask macOS's question if it never was. */
  canNotify?(ask: boolean): Promise<boolean>;
  notify?(n: { title: string; body: string; thread: string | null }): Promise<void>;
  /** A notification was clicked: the chat it was about. */
  onOpenChat?(cb: (thread: string) => void): () => void;
  openWindow?(tab?: string): Promise<void>;
  quit?(): Promise<void>;
  /** menu-bar app only: the tray icon follows the engine */
  setStatus?(state: TrayState): Promise<void>;
  /** Mac app only: how the panel sits, now and whenever that changes. Returns the unsubscribe. */
  onShell?(cb: (s: ShellState) => void): () => void;
  /** Mac app only, over Resolve: slide to the edge and leave the tab, or come back */
  minimize?(on: boolean): Promise<void>;
  setWidth?(width: number): Promise<void>;
  /** Mac app only: a key was pressed in the message box (true), or the message was sent (false) */
  typing?(on: boolean): Promise<void>;
  /** Mac app only: the right-click menu's "I'm streaming" */
  setStreaming?(on: boolean): Promise<void>;
  onStreaming?(cb: (on: boolean) => void): () => void;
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
