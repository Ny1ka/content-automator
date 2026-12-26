import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { RpcClient } from '../api/rpc';
import type { CaHost } from '../api/host';
import { fakeState, fakeWebSocketClass, job, type FakeState } from '../../tests/fakeDaemon';
import { applyTheme } from '../app/theme';
import { MenuBarApp } from './MenuBar';

function mount(st: FakeState, h?: Partial<CaHost>) {
  window.caHost = h ? ({ daemonInfo: async () => ({ ok: true, url: 'ws://127.0.0.1:1', token: 't' }), resolveStatus: async () => ({}), kind: 'menubar', ...h } as CaHost) : undefined;
  const WS = fakeWebSocketClass(st);
  const client = new RpcClient(async () => ({ url: 'ws://127.0.0.1:1', token: 't' }), { WebSocket: WS as unknown as typeof WebSocket });
  render(<MenuBarApp client={client} />);
}

const calls = (st: FakeState, m: string) => st.calls.filter((c) => c.method === m);

afterEach(() => {
  window.caHost = undefined;
});

function busy(): FakeState {
  const st = fakeState({ resolve: { state: 'offline' } });
  st.jobs = [
    job({ id: 'r', state: 'running', stage: 'index:transcript', progress: 0.4, eta_s: 300 }),
    job({ id: 'q', kind: 'build', state: 'queued', params: { vod: '/m/s.mp4', candidate: 2 } }),
    job({ id: 'b', kind: 'build', state: 'done', params: { vod: '/m/s.mp4', candidate: 1 },
      result: { deliverables: [{ name: 'short', video: '/r/short_v1.mp4', ir: '/e/v1.ir.json', timeline: null, headless: true, duration_s: 38, title: 'not a real place' }] } }),
    job({ id: 'i', kind: 'index', state: 'done', params: { vod: '/m/old.mp4' } }),
  ];
  return st;
}

describe('menu-bar app', () => {
  it('lists a finished New edit under Ready, with its render', async () => {
    const st = busy();
    st.jobs.unshift(job({ id: 'e', kind: 'edit', state: 'done', params: { footage: '/m/stream.mp4', style: 'funny_short' }, result: st.edit.result as unknown as Record<string, unknown> }));
    const openPath = vi.fn(async () => {});
    mount(st, { openPath });
    const row = (await screen.findByText('New edit · stream.mp4')).closest('article')!;
    await userEvent.click(within(row).getByRole('button', { name: /^Play/ }));
    expect(openPath).toHaveBeenCalledWith(expect.stringMatching(/c0_funny_short_v1\.mp4$/));
  });

  it('shows what is running, what is next, and what is ready; plays and reveals renders', async () => {
    const openPath = vi.fn(async () => {});
    const st = busy();
    mount(st, { openPath });
    const nowList = await screen.findByRole('region', { name: 'Now' });
    expect(await within(nowList).findByText('Index · 2026-12-18 stream.mp4')).toBeInTheDocument();
    expect(within(nowList).getByText('Then: Build · clip 2 · s.mp4.')).toBeInTheDocument();
    expect(screen.getByText('Resolve is closed: builds render straight to files.')).toBeInTheDocument();
    const ready = screen.getByRole('region', { name: 'Ready' });
    await userEvent.click(within(ready).getByRole('button', { name: 'Show in Finder' }));
    expect(calls(st, 'files.reveal')[0]!.params).toEqual({ path: '/r/short_v1.mp4' });
    await userEvent.click(within(ready).getByRole('button', { name: 'Play short_v1.mp4' }));
    expect(openPath).toHaveBeenCalledWith('/r/short_v1.mp4');
    await userEvent.click(within(ready).getByRole('button', { name: 'Build the best moment' }));
    await waitFor(() => expect(calls(st, 'build.submit')[0]!.params).toEqual({ vod: '/m/old.mp4', candidate: 1, target: 'auto' }));
  });

  it('tells the shell what the menu-bar icon should show: working, then paused, then idle', async () => {
    const setStatus = vi.fn(async () => {});
    const st = busy();
    mount(st, { setStatus });
    await waitFor(() => expect(setStatus).toHaveBeenLastCalledWith('working'));
    await userEvent.click(await screen.findByRole('switch', { name: 'I’m streaming' }));
    await waitFor(() => expect(setStatus).toHaveBeenLastCalledWith('paused'));
    await userEvent.click(screen.getByRole('button', { name: 'Resume' }));
    act(() => {
      st.jobs = st.jobs.map((j) => (j.state === 'running' || j.state === 'queued' ? { ...j, state: 'done' } : j));
    });
    await waitFor(() => expect(setStatus).toHaveBeenLastCalledWith('idle'), { timeout: 8000 });
  }, 12000);

  it('asks the shell to fit the popover to its content, and stops watching when it unmounts', async () => {
    const observed: Element[] = [];
    let disconnected = 0;
    vi.stubGlobal('ResizeObserver', class {
      constructor(private cb: () => void) {}
      observe(el: Element) { observed.push(el); this.cb(); }
      disconnect() { disconnected += 1; }
    });
    const fitHeight = vi.fn(async (_h: number) => {});
    mount(busy(), { fitHeight });
    await screen.findByRole('region', { name: 'Now' });
    await waitFor(() => expect(fitHeight).toHaveBeenCalled());
    expect(fitHeight.mock.calls.every(([h]) => Number.isInteger(h) && h >= 0)).toBe(true);
    expect(observed.some((el) => el.tagName === 'MAIN')).toBe(true);
    cleanup();
    expect(disconnected).toBeGreaterThan(0);
    vi.unstubAllGlobals();
  });

  it('pauses and resumes with the I’m streaming switch, even with OBS closed', async () => {
    const st = busy();
    mount(st);
    const sw = await screen.findByRole('switch', { name: 'I’m streaming' });
    await userEvent.click(sw);
    expect(st.settings.paused_by_hand).toBe(true);
    expect(await screen.findByText('Paused. Jobs wait until you resume.')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Resume' }));
    await waitFor(() => expect(st.settings.paused_by_hand).toBe(false));
  });

  it('indexes a VOD picked in the file dialog, and opens the full window', async () => {
    const st = busy();
    const openWindow = vi.fn(async () => {});
    mount(st, { chooseFile: async () => '/Users/me/Movies/new.mp4', openWindow });
    await userEvent.click(await screen.findByRole('button', { name: 'Index a VOD' }));
    await waitFor(() => expect(calls(st, 'index.submit')[0]!.params).toEqual({ vod: '/Users/me/Movies/new.mp4' }));
    await userEvent.click(screen.getByRole('button', { name: 'Review clips' }));
    expect(openWindow).toHaveBeenCalledWith('clips');
    await userEvent.click(screen.getByRole('button', { name: 'New edit' }));
    expect(openWindow).toHaveBeenCalledWith('edit');
  });

  it('hides shell-only buttons when there is no menu-bar host', async () => {
    mount(busy());
    await screen.findByRole('region', { name: 'Now' });
    expect(screen.queryByRole('button', { name: 'Index a VOD' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Quit the menu-bar app' })).toBeNull();
  });

  it('says how to start the engine when it isn’t running', async () => {
    const client = new RpcClient(async () => null, { maxBackoffMs: 50 });
    render(<MenuBarApp client={client} />);
    expect(await screen.findByText('The engine isn’t running')).toBeInTheDocument();
    act(() => client.stop());
  });
});

describe('theme', () => {
  it('follows the Mac’s appearance in system mode, and stays dark for the Resolve panel', () => {
    let light = true;
    const listeners: (() => void)[] = [];
    const mq = { get matches() { return light; }, addEventListener: (_: string, f: () => void) => listeners.push(f), removeEventListener: vi.fn() };
    vi.stubGlobal('matchMedia', () => mq);
    const el = document.createElement('html');
    const stop = applyTheme('system', el);
    expect(el.dataset.theme).toBe('light');
    light = false;
    listeners.forEach((f) => f());
    expect(el.dataset.theme).toBe('dark');
    stop();
    applyTheme('dark', el);
    expect(el.dataset.theme).toBe('dark');
    vi.unstubAllGlobals();
  });
});
