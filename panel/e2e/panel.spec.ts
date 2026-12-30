import { expect, test } from '@playwright/test';
import { fakeState, job, learnedPreset, type FakeState } from '../tests/fakeDaemon';
import { WS_URL, axe, macHost, noOverflow, withDaemon } from './helpers';

const WIDTHS = [360, 560] as const;

test.use({ locale: 'en-US', timezoneId: 'UTC' });

function firstRun(resolveOk: boolean): FakeState {
  const st = fakeState(resolveOk ? {} : { resolve: { state: 'offline' } });
  st.settings.first_run_done = false;
  Object.assign(st.ai.tier2, { available: false, using: null });
  return st;
}

for (const width of WIDTHS) {
  test.describe(`at ${width}px`, () => {
    test.use({ viewport: { width, height: 900 } });

    test('gallery matches its baseline', async ({ page }) => {
      await page.goto('/#/gallery');
      await expect(page.getByRole('heading', { name: 'Components' })).toBeVisible();
      await expect(page).toHaveScreenshot(`gallery-${width}.png`, { fullPage: true });
      await noOverflow(page);
    });

    test('settings pages match their baselines', async ({ page }) => {
      const st = fakeState();
      st.presets.push(learnedPreset());
      await withDaemon(page, st);
      await page.goto('/');
      await page.getByRole('button', { name: 'Settings' }).click();
      await expect(page.getByRole('button', { name: /^DaVinci Resolve.*Connected/ })).toBeVisible();
      await expect(page).toHaveScreenshot(`settings-${width}.png`, { fullPage: true });
      await noOverflow(page);
      await axe(page, 'settings');
      for (const [row, id, ready] of [
        [/^Usual style/, 'styles', 'Learned from 3 videos'],
        [/^What edits include/, 'include', 'Sound effects'],
        [/^Folders/, 'folders', 'Finished edits'],
        [/^Memes and media/, 'media', 'Library: 23 files'],
        [/^Twitch/, 'twitch', 'Not connected'],
        [/^DaVinci Resolve/, 'resolve', 'Open edits in Resolve'],
        [/^Appearance/, 'look', 'Same as this Mac'],
        [/^This Mac/, 'mac', '665 MB'],
      ] as const) {
        await page.getByRole('button', { name: row }).click();
        await expect(page.getByText(ready).first()).toBeVisible();
        await expect(page).toHaveScreenshot(`settings-${id}-${width}.png`, { fullPage: true });
        await noOverflow(page);
        await axe(page, `settings: ${id}`);
        await page.getByRole('button', { name: 'Back' }).click();
      }
    });

    test('a style’s pages match their baselines', async ({ page }) => {
      const st = fakeState();
      st.presets.push(learnedPreset());
      await withDaemon(page, st);
      await page.goto('/');
      await page.getByRole('button', { name: 'Settings' }).click();
      await page.getByRole('button', { name: /^Usual style/ }).click();
      await page.getByRole('button', { name: 'Open Funny short' }).click();
      await expect(page.getByRole('button', { name: /^Last check/ })).toBeVisible();
      await expect(page).toHaveScreenshot(`style-${width}.png`, { fullPage: true });
      await noOverflow(page);
      await axe(page, 'style');
      for (const [row, id, title] of [
        [/^What it learned/, 'learned', 'What it learned'],
        [/^Fine-tune/, 'tune', 'Fine-tune'],
        [/^Last check/, 'check', 'Last check'],
      ] as const) {
        await page.getByRole('button', { name: row }).click();
        await expect(page.getByRole('heading', { name: title })).toBeVisible();
        await expect(page).toHaveScreenshot(`style-${id}-${width}.png`, { fullPage: true });
        await noOverflow(page);
        await axe(page, `style: ${id}`);
        await page.getByRole('button', { name: 'Back' }).click();
      }
    });

    test('first run matches its baselines, and passes axe at every step', async ({ page }) => {
      await withDaemon(page, firstRun(false), { tall: false });
      await page.goto('/');
      await expect(page.getByText(/I can’t reach DaVinci Resolve/)).toBeVisible();
      await expect(page).toHaveScreenshot(`firstrun-resolve-${width}.png`);
      await axe(page, 'step 1');
      await page.getByRole('button', { name: 'Continue' }).click();
      await expect(page.getByText('14 recordings in it')).toBeVisible();
      await expect(page).toHaveScreenshot(`firstrun-folders-${width}.png`);
      await axe(page, 'step 2');
      await page.getByRole('button', { name: 'Continue' }).click();
      await page.getByRole('button', { name: 'Download Qwen3.5 9B' }).click();
      await expect(page.getByRole('progressbar', { name: 'Downloading' })).toBeVisible();
      await expect(page).toHaveScreenshot(`firstrun-model-${width}.png`);
      await axe(page, 'step 3');
      await page.getByRole('button', { name: 'Continue' }).click();
      await expect(page.getByRole('button', { name: /^Vertical short/ })).toBeVisible();
      await expect(page).toHaveScreenshot(`firstrun-style-${width}.png`);
      await axe(page, 'step 4');
      await noOverflow(page);
    });
  });
}

for (const scheme of ['dark', 'light'] as const) {
  test(`the free window follows the Mac (${scheme}), at its smallest`, async ({ page }) => {
    await page.setViewportSize({ width: 320, height: 420 });
    await page.emulateMedia({ colorScheme: scheme });
    await withDaemon(page, fakeState({ resolve: { state: 'offline' } }), { tall: false });
    await macHost(page, { mode: 'free', minimized: false, width: 380 });
    await page.goto('/#/window');
    await expect(page.getByRole('heading', { name: 'What do you want to edit?' })).toBeVisible();
    await expect(page.locator('html')).toHaveAttribute('data-theme', scheme);
    await expect(page.getByRole('button', { name: 'Minimize to the edge' })).toBeHidden(); // the Mac's own button does it
    await axe(page, `free ${scheme}`);
    await noOverflow(page);
  });
}

test('over Resolve it is dark, minimizes to the tab and comes back with everything in place', async ({ page }) => {
  await page.setViewportSize({ width: 380, height: 800 });
  await page.emulateMedia({ colorScheme: 'light' });
  const st = fakeState();
  st.jobs = [job({ id: 'r', state: 'running', stage: 'index:transcript', progress: 0.62, eta_s: 360 })];
  await withDaemon(page, st, { tall: false });
  await macHost(page, { mode: 'attached', minimized: false, width: 380 });
  await page.goto('/#/window');
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  const box = page.getByRole('textbox', { name: 'Message the editor' });
  await box.fill('the bot part, big capt');
  await page.getByRole('button', { name: 'Minimize to the edge' }).click();
  await expect(page.getByRole('button', { name: 'Open Content Automator, working' })).toBeVisible();
  await expect(box).toBeHidden();
  await axe(page, 'tab');
  await page.getByRole('button', { name: /^Open Content Automator/ }).click();
  await expect(box).toHaveValue('the bot part, big capt');
  // Resolve closes: the same page becomes the free window.
  await page.evaluate(() => (window as unknown as { moveTo2: (s: object) => void }).moveTo2({ mode: 'free' }));
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
  await expect(box).toHaveValue('the bot part, big capt');
});

test('connecting Twitch matches its baseline', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 900 });
  await withDaemon(page, fakeState());
  await page.goto('/');
  await page.getByRole('button', { name: 'Settings' }).click();
  await page.getByRole('button', { name: /^Twitch/ }).click();
  const twitch = page.locator('section', { hasText: 'Reads chat replays' }).first();
  await page.getByRole('button', { name: 'Connect Twitch' }).click();
  await page.getByLabel('Client ID').fill('abcdefghij0123456789abcdefghij');
  await page.getByRole('button', { name: 'Connect Twitch' }).click();
  await expect(page.getByText('WDJB-MJHT')).toBeVisible();
  await expect(twitch).toHaveScreenshot('settings-twitch-code-360.png');
  await axe(page, 'twitch code');
  await expect(page.getByText('Connected as nyika')).toBeVisible({ timeout: 8000 });
  await noOverflow(page);
});

test('engine-down screen matches its baseline', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 640 });
  await withDaemon(page, null);
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'The editor isn’t running' })).toBeVisible();
  await expect(page).toHaveScreenshot('engine-down-360.png');
});

test('the gallery and the question before clearing pass axe', async ({ page }) => {
  await page.goto('/#/gallery');
  await axe(page, 'gallery');
  await withDaemon(page, fakeState());
  await page.goto('about:blank'); // a real load, so the fake engine is there
  await page.goto('/');
  await page.getByRole('button', { name: 'Settings' }).click();
  await page.getByRole('button', { name: /^This Mac/ }).click();
  await expect(page.getByText('665 MB')).toBeVisible();
  await page.getByRole('button', { name: 'Clear', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Clear 665 MB' })).toBeVisible();
  await axe(page, 'settings confirm');
});

test('first run works in the smallest window, by keyboard alone, in the light', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 420 });
  await page.emulateMedia({ colorScheme: 'light' });
  const st = firstRun(true);
  await withDaemon(page, st, { tall: false });
  await page.goto('/#/window');
  await expect(page.getByText(/DaVinci Resolve is open, on the project Stream edits/)).toBeVisible();
  const go = page.getByRole('button', { name: 'Continue' });
  await go.focus();
  for (const ready of ['14 recordings in it', 'Speech to text', 'Vertical short']) {
    await page.keyboard.press('Enter');
    await expect(page.getByText(ready).first()).toBeVisible();
    await noOverflow(page);
    await axe(page, `first run, small: ${ready}`);
  }
  await expect(page).toHaveScreenshot('firstrun-style-light-320.png');
  await page.keyboard.press('Enter'); // the same button, now Start
  await expect(page.getByRole('heading', { name: 'What do you want to edit?' })).toBeVisible();
  expect(st.settings.first_run_done).toBe(true);
});

test('settings work in the smallest panel, in the light, by keyboard alone', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 420 });
  const st = fakeState();
  st.presets.push(learnedPreset());
  st.settings.appearance = 'light';
  await withDaemon(page, st);
  await page.goto('/#/window');
  await page.getByRole('button', { name: 'Settings' }).focus();
  await page.keyboard.press('Enter');
  await page.getByRole('button', { name: /^Usual style/ }).focus();
  await page.keyboard.press('Enter');
  await expect(page.getByText('Learned from 3 videos')).toBeVisible();
  await noOverflow(page);
  await axe(page, 'styles, light');
  await expect(page).toHaveScreenshot('settings-styles-light-320.png');
  await page.getByRole('button', { name: /^Funny short/ }).focus();
  await page.keyboard.press('Tab'); // its own chevron is the next stop
  await expect(page.getByRole('button', { name: 'Open Funny short' })).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('switch', { name: 'Usual style' })).toBeVisible();
  await noOverflow(page);
  await axe(page, 'style, light');
  await expect(page).toHaveScreenshot('style-light-320.png');
});

test('motion stops under Reduce Motion', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/#/gallery');
  const names = await page.evaluate(() =>
    [...document.querySelectorAll('.ca-spinner, .ca-progress__fill, .ca-btn, .ca-toggle__thumb')].map((el) => {
      const s = getComputedStyle(el);
      return `${s.animationName}|${s.transitionDuration}`;
    }),
  );
  expect(names.length).toBeGreaterThan(3);
  for (const n of names) expect(n).toMatch(/^none\|0s/);
});

test('the built panel runs from file:// with the plugin host, like inside Resolve', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(String(e)));
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
  const st = fakeState();
  await withDaemon(page, st);
  // What plugin/preload.js exposes; main.js reads daemon.json for it.
  await page.addInitScript((url) => {
    (window as unknown as { caHost: unknown }).caHost = {
      daemonInfo: async () => ({ ok: true, url, token: 't' }),
      resolveStatus: async () => ({ ok: false }),
    };
  }, WS_URL);
  const { pathToFileURL } = await import('node:url');
  const { resolve } = await import('node:path');
  await page.goto(pathToFileURL(resolve('dist/index.html')).href);
  await expect(page.getByRole('heading', { name: 'What do you want to edit?' })).toBeVisible();
  await expect.poll(() => st.calls.map((c) => c.method)).toContain('presets.list');
  expect(errors).toEqual([]);
});
