import { invoke } from '@tauri-apps/api/core';
import type { CaHost, FileDrop, TrayState } from './host';

type Invoke = <T>(cmd: string, args?: Record<string, unknown>) => Promise<T>;
/** Tauri's drag-drop event, as `getCurrentWebview().onDragDropEvent` delivers it (physical pixels). */
export interface DragDropPayload {
  type: 'enter' | 'over' | 'drop' | 'leave';
  paths?: string[];
  position?: { x: number; y: number };
}
type DragDropListen = (handler: (e: { payload: DragDropPayload }) => void) => Promise<() => void>;

const listenDragDrop: DragDropListen = async (handler) => {
  const { getCurrentWebview } = await import('@tauri-apps/api/webview');
  return getCurrentWebview().onDragDropEvent(handler);
};

/** Tauri's physical-pixel drag events as the page's CSS-pixel FileDrop. */
export function toFileDrop(p: DragDropPayload, scale: number): FileDrop {
  const type = p.type === 'drop' ? 'drop' : p.type === 'leave' ? 'leave' : 'over';
  return { type, paths: p.paths ?? [], x: (p.position?.x ?? 0) / scale, y: (p.position?.y ?? 0) / scale };
}

/** True inside the menu-bar app's webview (Tauri sets this before any page script runs). */
export function inTauri(): boolean {
  return typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window;
}

/** The host functions, as the menu-bar app's own commands (panel/src-tauri/src/lib.rs). */
export function tauriHost(call: Invoke = invoke, dragDrop: DragDropListen = listenDragDrop): CaHost {
  return {
    kind: 'menubar',
    daemonInfo: () => call('daemon_info'),
    resolveStatus: () => call('resolve_status'),
    chooseFile: (defaultPath) => call<string | null>('choose_file', { defaultPath: defaultPath ?? null }),
    chooseFolder: (defaultPath) => call<string | null>('choose_folder', { defaultPath: defaultPath ?? null }),
    openPath: (path) => call<void>('open_path', { path }),
    openWindow: (tab) => call<void>('open_window', { tab: tab ?? null }),
    setStatus: (state: TrayState) => call<void>('set_status', { state }),
    fitHeight: (height) => call<void>('fit_popover', { height }),
    quit: () => call<void>('quit'),
    onFileDrop: (cb) => {
      let off: (() => void) | undefined;
      let gone = false;
      void dragDrop((e) => cb(toFileDrop(e.payload, window.devicePixelRatio || 1))).then((u) => {
        if (gone) u();
        else off = u;
      });
      return () => {
        gone = true;
        off?.();
      };
    },
  };
}

/** Give the page its host in the menu-bar app; in Resolve, the plugin's preload has already done it. */
export function installTauriHost(): void {
  if (inTauri() && !window.caHost) window.caHost = tauriHost();
}
