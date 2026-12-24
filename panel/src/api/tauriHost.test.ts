import { afterEach, describe, expect, it, vi } from 'vitest';
import { inTauri, installTauriHost, tauriHost } from './tauriHost';
import { windowTab } from '../app/App';
import { host } from './host';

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
    await h.fitHeight?.(412);
    await h.quit?.();
    expect(call.mock.calls).toEqual([
      ['daemon_info'],
      ['choose_file', { defaultPath: '~/Movies' }],
      ['choose_folder', { defaultPath: null }],
      ['open_path', { path: '/r/short.mp4' }],
      ['open_window', { tab: 'clips' }],
      ['open_window', { tab: null }],
      ['set_status', { state: 'working' }],
      ['fit_popover', { height: 412 }],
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
    expect(windowTab('#/window/nope')).toBeNull();
    expect(windowTab('#/window')).toBeNull();
    expect(windowTab('#/menubar')).toBeNull();
  });
});
