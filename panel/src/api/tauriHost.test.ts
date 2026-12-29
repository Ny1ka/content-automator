import { afterEach, describe, expect, it, vi } from 'vitest';
import { inTauri, installTauriHost, tauriHost, toFileDrop, type DragDropPayload } from './tauriHost';
import { windowTab } from '../app/App';
import { host, type ShellState } from './host';

afterEach(() => {
  window.caHost = undefined;
  delete (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__;
});

describe('menu-bar app host', () => {
  it('maps every host function to its own command, with camelCase arguments', async () => {
    const call = vi.fn(async (..._args: unknown[]) => null);
    const h = tauriHost(call as never);
    expect(h.kind).toBe('menubar');
    await h.daemonInfo();
    await h.chooseFile?.('~/Movies');
    await h.chooseFolder?.();
    await h.openPath?.('/r/short.mp4');
    await h.openWindow?.('clips');
    await h.openWindow?.();
    await h.setStatus?.('working');
    await h.minimize?.(true);
    await h.setWidth?.(412);
    await h.typing?.(true);
    await h.setStreaming?.(false);
    await h.quit?.();
    expect(call.mock.calls).toEqual([
      ['daemon_info'],
      ['choose_file', { defaultPath: '~/Movies' }],
      ['choose_folder', { defaultPath: null }],
      ['open_path', { path: '/r/short.mp4' }],
      ['open_window', { tab: 'clips' }],
      ['open_window', { tab: null }],
      ['set_status', { state: 'working' }],
      ['minimize', { on: true }],
      ['set_width', { width: 412 }],
      ['typing', { on: true }],
      ['set_streaming', { on: false }],
      ['quit'],
    ]);
  });

  it('installs only inside Tauri, and never over the Resolve plugin’s host', () => {
    installTauriHost();
    expect(inTauri()).toBe(false);
    expect(window.caHost).toBeUndefined();
    (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {};
    const resolveHost = { kind: 'resolve' } as never;
    window.caHost = resolveHost;
    installTauriHost();
    expect(window.caHost).toBe(resolveHost);
    window.caHost = undefined;
    installTauriHost();
    expect(host()?.kind).toBe('menubar');
  });

  it('opens the full window on a real tab only', () => {
    expect(windowTab('#/window/clips')).toBe('clips');
    expect(windowTab('#/window/polish')).toBe('polish');
    expect(windowTab('#/window/edit')).toBe('edit');
    expect(windowTab('#/window/nope')).toBeNull();
    expect(windowTab('#/window')).toBeNull();
    expect(windowTab('#/menubar')).toBeNull();
  });

  it('says how the panel sits, first when asked and then on every change', async () => {
    let send: ((s: ShellState) => void) | undefined;
    const unlisten = vi.fn();
    let answer: (s: ShellState) => void = () => undefined;
    const call = vi.fn(() => new Promise((r) => (answer = r as never)));
    const h = tauriHost(call as never, undefined, (async (_e: string, f: never) => ((send = f), unlisten)) as never);
    const got: ShellState[] = [];
    const off = h.onShell!((s) => got.push(s));
    const free: ShellState = { mode: 'free', minimized: false, width: 380 };
    const attached: ShellState = { ...free, mode: 'attached' };
    expect(call).not.toHaveBeenCalled(); // not before it's listening: a change in between would be missed
    await vi.waitFor(() => expect(call).toHaveBeenCalledWith('shell_state'));
    send!(attached); // Resolve opened before the first answer came back: that answer is old news
    answer(free);
    await Promise.resolve();
    expect(got).toEqual([attached]);
    off();
    await Promise.resolve();
    expect(unlisten).toHaveBeenCalledOnce();
  });

  it('opens the chat of a clicked notification, also when the click started the app', async () => {
    const waiting = ['t1', null, 't2'];
    let clicked: (() => void) | undefined;
    const call = vi.fn(async (cmd: string) => (cmd === 'take_chat' ? waiting.shift() : undefined));
    const h = tauriHost(call as never, undefined, (async (_e: string, f: () => void) => ((clicked = f), () => undefined)) as never);
    const got: string[] = [];
    h.onOpenChat!((id) => got.push(id));
    await vi.waitFor(() => expect(got).toEqual(['t1']));
    clicked!();
    clicked!();
    await vi.waitFor(() => expect(got).toEqual(['t1', 't2']));
    await h.notify!({ title: 'a', body: 'b', thread: 't1' });
    expect(call).toHaveBeenLastCalledWith('show_notification', { title: 'a', body: 'b', chat: 't1' });
  });

  it('turns Tauri window drops into CSS-pixel drops for the drop zones', async () => {
    expect(toFileDrop({ type: 'drop', paths: ['/m/a.mp4'], position: { x: 200, y: 100 } }, 2)).toEqual({ type: 'drop', paths: ['/m/a.mp4'], x: 100, y: 50 });
    expect(toFileDrop({ type: 'enter', paths: ['/m/a.mp4'], position: { x: 2, y: 2 } }, 1).type).toBe('over');
    expect(toFileDrop({ type: 'leave' }, 1)).toEqual({ type: 'leave', paths: [], x: 0, y: 0 });
    let handler: ((e: { payload: DragDropPayload }) => void) | undefined;
    const unlisten = vi.fn();
    const h = tauriHost((async () => undefined) as never, async (f) => ((handler = f), unlisten));
    const got: string[] = [];
    const off = h.onFileDrop!((e) => got.push(`${e.type}:${e.paths.join(',')}`));
    await Promise.resolve();
    handler!({ payload: { type: 'drop', paths: ['/m/b.mp4'], position: { x: 0, y: 0 } } });
    expect(got).toEqual(['drop:/m/b.mp4']);
    off();
    expect(unlisten).toHaveBeenCalled();
  });
});
