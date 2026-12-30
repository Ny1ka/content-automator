// Shared by the end-to-end tests.
import AxeBuilder from '@axe-core/playwright';
import { expect, type Page } from '@playwright/test';
import { reply, type FakeState } from '../tests/fakeDaemon';

export const WS_URL = 'ws://127.0.0.1:59999';

/** Point the panel at a fake daemon: the dev discovery endpoint plus a mocked WebSocket. Returns how the
 * engine tells the panel something by itself. */
export async function withDaemon(page: Page, st: FakeState | null, { tall = true } = {}): Promise<(method: string, params: unknown) => void> {
  let tell: (raw: string) => void = () => undefined;
  if (tall) {
    // The panel scrolls inside its window. Let it grow instead, so a full-page screenshot has all of it.
    await page.addInitScript(() =>
      document.addEventListener('DOMContentLoaded', () => {
        const s = document.createElement('style');
        s.textContent = 'html, body, #root { height: auto } .ca-window { position: relative; min-height: 100vh } .ca-window, .ca-window > .ca-app { overflow: visible }';
        document.head.append(s);
      }),
    );
  }
  // the fake jobs carry a fixed clock (fakeDaemon NOW); pin the page an hour later so "Finished 5:06 PM"
  // doesn't turn into a date as the real calendar moves on
  await page.clock.setFixedTime(new Date((1_797_700_000 + 3600) * 1000));
  await page.route('**/__ca/daemon', (route) =>
    st ? route.fulfill({ json: { url: WS_URL, token: 't' } }) : route.fulfill({ status: 404, body: '{}' }),
  );
  if (st) {
    await page.routeWebSocket(WS_URL, (ws) => {
      tell = (raw) => ws.send(raw);
      ws.onMessage((m) => {
        const out = reply(st, String(m));
        if (out) ws.send(out);
      });
    });
  }
  return (method, params) => tell(JSON.stringify({ jsonrpc: '2.0', method, params }));
}

export async function axe(page: Page, label: string) {
  // Rejected clip cards are dimmed to 55% by the design system; see design/proposals/ClipCard-rejected-contrast.md.
  // a message that's still fading in has less contrast than it ends up with (a spinner never ends, so don't wait for that)
  await page.evaluate(() => Promise.allSettled(document.getAnimations().filter((a) => a.effect?.getComputedTiming().endTime !== Infinity).map((a) => a.finished)));
  const res = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).exclude('.ca1-clip.is-rejected').analyze();
  expect(res.violations.map((v) => `${label} ${v.id}: ${v.nodes.map((n) => n.target.join(' ') + " " + JSON.stringify(n.any[0]?.data)).join(', ')}`)).toEqual([]);
}

export async function noOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(0);
}

/** The Mac app around the page: how the panel sits, and what the page asks of it. */
export async function macHost(page: Page, first: { mode: 'attached' | 'free'; minimized: boolean; width: number }) {
  // Behind the page the system draws its own glass, dark or light. A flat color stands in for it.
  await page.addInitScript(() =>
    document.addEventListener('DOMContentLoaded', () => {
      const s = document.createElement('style');
      s.textContent = 'html[data-theme="dark"] { background: #505050 } html[data-theme="light"] { background: #d0d0d0 }';
      document.head.append(s);
    }),
  );
  await page.addInitScript(
    ({ url, first }) => {
      let tell: (s: unknown) => void = () => undefined;
      let now = first;
      const set = (s: Partial<typeof first>) => tell((now = { ...now, ...s }));
      Object.assign(window, {
        moveTo2: set,
        caHost: {
          kind: 'menubar',
          daemonInfo: async () => ({ ok: true, url, token: 't' }),
          resolveStatus: async () => ({}),
          chooseFile: async () => null,
          openPath: async () => {},
          setStatus: async () => {},
          onShell: (cb: typeof tell) => ((tell = cb), cb(now), () => undefined),
          minimize: async (on: boolean) => set({ minimized: on }),
          setWidth: async (width: number) => set({ width }),
        },
      });
    },
    { url: WS_URL, first },
  );
}
