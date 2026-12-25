import { invoke } from '@tauri-apps/api/core';
import type { CaHost, TrayState } from './host';

type Invoke = <T>(cmd: string, args?: Record<string, unknown>) => Promise<T>;

/** True inside the menu-bar app's webview (Tauri sets this before any page script runs). */
export function inTauri(): boolean {
  return typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window;
}

/** The host functions, as the menu-bar app's own commands (panel/src-tauri/src/lib.rs). */
export function tauriHost(call: Invoke = invoke): CaHost {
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
  };
}

/** Give the page its host in the menu-bar app; in Resolve, the plugin's preload has already done it. */
export function installTauriHost(): void {
  if (inTauri() && !window.caHost) window.caHost = tauriHost();
}
