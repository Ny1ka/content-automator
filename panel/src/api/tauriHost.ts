import { convertFileSrc, invoke } from '@tauri-apps/api/core';
import type { CaHost, FileDrop, ShellState, TrayState } from './host';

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

type Listen = <T>(event: string, handler: (payload: T) => void) => Promise<() => void>;

const listenEvent: Listen = async (event, handler) => {
  const { listen } = await import('@tauri-apps/api/event');
  return listen(event, (e) => handler(e.payload as Parameters<typeof handler>[0]));
};

/** An unsubscribe for a listener that is still being set up. */
function later(setup: Promise<() => void>): () => void {
  let off: (() => void) | undefined;
  let gone = false;
  void setup.then((u) => {
    if (gone) u();
    else off = u;
  });
  return () => {
    gone = true;
    off?.();
  };
}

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
export function tauriHost(call: Invoke = invoke, dragDrop: DragDropListen = listenDragDrop, listen: Listen = listenEvent): CaHost {
  return {
    kind: 'menubar',
    daemonInfo: () => call('daemon_info'),
    resolveStatus: () => call('resolve_status'),
    chooseFile: (defaultPath) => call<string | null>('choose_file', { defaultPath: defaultPath ?? null }),
    chooseFolder: (defaultPath) => call<string | null>('choose_folder', { defaultPath: defaultPath ?? null }),
    chooseFootage: (defaultPath) => call<string[]>('choose_footage', { defaultPath: defaultPath ?? null }),
    openPath: (path) => call<void>('open_path', { path }),
    videoUrl: async (path) => convertFileSrc(await call<string>('allow_video', { path })),
    canNotify: (ask) => call<boolean>('can_notify', { ask }),
    notify: ({ title, body, thread }) => call<void>('show_notification', { title, body, chat: thread }),
    onOpenChat: (cb) => {
      const take = () => void call<string | null>('take_chat').then((id) => id && cb(id));
      const listening = listen<null>('ca-chat', take);
      listening.then(take, take); // the click may be what started the app
      return later(listening);
    },
    openWindow: (tab) => call<void>('open_window', { tab: tab ?? null }),
    setStatus: (state: TrayState) => call<void>('set_status', { state }),
    onShell: (cb) => {
      let heard = false; // an event that beats the first answer is newer than it
      const listening = listen<ShellState>('ca-shell', (s) => {
        heard = true;
        cb(s);
      });
      // asked only once it's listening, or a change in between would go unnoticed
      const ask = () => void call<ShellState>('shell_state').then((s) => heard || cb(s));
      listening.then(ask, ask);
      return later(listening);
    },
    minimize: (on) => call<void>('minimize', { on }),
    setWidth: (width) => call<void>('set_width', { width }),
    typing: (on) => call<void>('typing', { on }),
    setStreaming: (on) => call<void>('set_streaming', { on }),
    onStreaming: (cb) => later(listen<boolean>('ca-streaming', cb)),
    quit: () => call<void>('quit'),
    onFileDrop: (cb) => later(dragDrop((e) => cb(toFileDrop(e.payload, window.devicePixelRatio || 1)))),
  };
}

/** Give the page its host in the menu-bar app; in Resolve, the plugin's preload has already done it. */
export function installTauriHost(): void {
  if (inTauri() && !window.caHost) window.caHost = tauriHost();
}
