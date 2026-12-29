import { expect, test } from '@playwright/test';
import { MOCKUP_GUIDANCE, detectResult, fakeState, job, learnedPreset, polishRange, type FakeState } from '../tests/fakeDaemon';
import { WS_URL, axe, macHost, noOverflow, withDaemon } from './helpers';

const WIDTHS = [360, 560] as const;

test.use({ locale: 'en-US', timezoneId: 'UTC' });

function busyQueue(): FakeState {
  return fakeState({
    jobs: [
      job({ id: 'a', state: 'running', stage: 'index:shots', progress: 0.64, eta_s: 360 }),
      job({ id: 'b', state: 'queued', params: { vod: '/Users/me/Movies/RANKING STREAMERS.mp4' } }),
      job({ id: 'c', state: 'failed', stage: 'index:audio', params: { vod: '/Users/me/Movies/broken.mkv' }, error: 'RuntimeError: ffmpeg could not read the file' }),
      job({ id: 'd', state: 'done', params: { vod: '/Users/me/Movies/2026-12-11 stream.mp4' } }),
    ],
  });
}

function firstRun(resolveOk: boolean): FakeState {
  const st = fakeState(resolveOk ? {} : { resolve: { state: 'offline' } });
  st.settings.first_run_done = false;
  st.ai.tier2.available = false;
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

    test('new edit matches its baselines: empty, filled, working, done', async ({ page }) => {
      const st = fakeState();
      st.presets.push(learnedPreset());
      await withDaemon(page, st);
      await page.goto('/#/tabs/edit');
      await expect(page.getByRole('button', { name: 'Edit video' })).toBeDisabled();
      await expect(page.getByRole('button', { name: /Funny short/ })).toBeVisible();
      await expect(page).toHaveScreenshot(`edit-empty-${width}.png`, { fullPage: true });
      await noOverflow(page);
      await page.getByRole('button', { name: /Funny short/ }).click();
      await page.getByRole('textbox', { name: 'Paste a video or folder path' }).fill('/Users/me/Movies/2026-12-18 stream.mp4');
      await page.keyboard.press('Enter');
      await page.getByRole('textbox', { name: 'How should it be edited?' }).fill(MOCKUP_GUIDANCE);
      // the chips come back a moment after typing stops (debounced)
      await expect(page.locator('.ca1-chip', { hasText: 'Where I lose to the bot' })).toBeVisible();
      await expect(page.locator('.ca1-chip', { hasText: 'No music' })).toBeVisible();
      await expect(page.getByText('Indexed')).toBeVisible();
      await page.locator('summary', { hasText: 'More options' }).click();
      await expect(page).toHaveScreenshot(`edit-filled-${width}.png`, { fullPage: true });
      await axe(page, 'new edit, filled');
      await noOverflow(page);
      await page.getByRole('button', { name: 'Edit video' }).click();
      await expect(page.getByRole('button', { name: 'Cancel' })).toBeVisible();
      await expect(page.getByText('4 min left')).toBeVisible();
      await expect(page).toHaveScreenshot(`edit-working-${width}.png`, { fullPage: true });
      await axe(page, 'new edit, working');
      await noOverflow(page);
    });

    test('new edit on a folder matches its baseline', async ({ page }) => {
      const st = fakeState();
      st.presets.push(learnedPreset());
      await withDaemon(page, st);
      await page.goto('/#/tabs/edit');
      await page.getByRole('button', { name: /Funny short/ }).click();
      await page.getByRole('button', { name: 'Use your recordings folder (Movies)' }).click();
      await expect(page.getByText('Movies · 3 videos · 1 indexed')).toBeVisible();
      await expect(page).toHaveScreenshot(`edit-folder-${width}.png`, { fullPage: true });
      await axe(page, 'new edit, folder');
      await noOverflow(page);
    });

    test('a finished new edit matches its baseline', async ({ page }) => {
      const st = fakeState();
      st.presets.push(learnedPreset());
      st.jobs = [job({ id: 'e1', kind: 'edit', state: 'done', progress: 1, params: { footage: '/Users/me/Movies/2026-12-18 stream.mp4', style: 'funny_short' }, result: st.edit.result as unknown as Record<string, unknown> })];
      await page.addInitScript(() => localStorage.setItem('ca.edit.job', 'e1'));
      await withDaemon(page, st);
      await page.goto('/#/tabs/edit');
      await expect(page.getByText('I can’t believe the bot beat me')).toBeVisible();
      await expect(page.getByRole('button', { name: 'Use 48:12 instead' })).toBeVisible();
      await expect(page).toHaveScreenshot(`edit-done-${width}.png`, { fullPage: true });
      await axe(page, 'new edit, done');
      await noOverflow(page);
    });

    test('jobs screen matches its baseline', async ({ page }) => {
      await withDaemon(page, busyQueue());
      await page.goto('/#/tabs/edit');
      await page.getByRole('tab', { name: 'Jobs' }).click();
      await expect(page.getByText('6 min left')).toBeVisible();
      await expect(page.getByRole('tab', { name: 'New edit' })).toBeVisible();
      await expect(page).toHaveScreenshot(`jobs-${width}.png`, { fullPage: true });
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

    test('clips screen matches its baseline', async ({ page }) => {
      const st = busyQueue();
      st.detect = detectResult();
      await withDaemon(page, st);
      await page.goto('/#/tabs/edit');
      await page.getByRole('tab', { name: 'Clips' }).click();
      await expect(page.getByText('4 moments found in 1 m 58 s')).toBeVisible();
      await expect(page.locator('.ca1-thumb__img').first()).toBeVisible();
      await expect(page).toHaveScreenshot(`clips-${width}.png`, { fullPage: true });
      await axe(page, 'clips');
      await noOverflow(page);
      await page.getByRole('listitem', { name: /He checks/ }).focus();
      await page.keyboard.press('j');
      await expect(page.getByRole('listitem', { name: /Sketch is funny/ })).toBeFocused();
    });

    test('segments view matches its baseline', async ({ page }) => {
      const st = busyQueue();
      st.detect = detectResult();
      await withDaemon(page, st);
      await page.goto('/#/tabs/edit');
      await page.getByRole('tab', { name: 'Clips' }).click();
      await page.getByRole('radio', { name: 'Segments' }).click();
      await expect(page.getByRole('listitem', { name: /Door Dash Wrapped/ })).toBeVisible();
      await page.getByRole('listitem', { name: /Drake/ }).getByRole('button', { name: 'Build' }).click();
      await expect(page.getByText('Building “Drake’s Stream”. Follow it in Jobs.')).toBeVisible();
      await expect(page).toHaveScreenshot(`segments-${width}.png`, { fullPage: true });
      await axe(page, 'segments');
      await noOverflow(page);
      await page.getByRole('radio', { name: 'Find' }).click();
      await page.getByLabel('Describe the part').fill('door dash');
      await page.getByRole('button', { name: 'Find' }).click();
      await expect(page.getByText(/Best match at/)).toBeVisible();
      await axe(page, 'segments find');
      await noOverflow(page);
    });

    test('presets tab matches its baseline', async ({ page }) => {
      const st = fakeState();
      st.presets.splice(1, 0, learnedPreset());
      st.settings.default_preset = 'funny_short';
      await withDaemon(page, st);
      await page.goto('/#/tabs/edit');
      await page.getByRole('tab', { name: 'Presets' }).click();
      await expect(page.getByRole('region', { name: 'Funny short preset' })).toBeVisible();
      await expect(page.getByText('reel_0412.mp4')).toBeVisible();
      await expect(page.getByRole('region', { name: 'Learn style' })).toBeVisible();
      await expect(page.getByRole('slider', { name: 'Zoom', exact: true })).toBeHidden(); // folded under Fine-tune
      await expect(page).toHaveScreenshot(`presets-${width}.png`, { fullPage: true });
      await axe(page, 'presets');
      await noOverflow(page);
      await page.getByText('Fine-tune', { exact: true }).click();
      await page.getByText('What it learned', { exact: true }).click();
      await page.getByText('All 4 measurements', { exact: true }).click();
      await expect(page.getByRole('slider', { name: 'Zoom', exact: true })).toBeVisible();
      await expect(page).toHaveScreenshot(`presets-open-${width}.png`, { fullPage: true });
      await axe(page, 'presets, all open');
      await noOverflow(page);
      await page.getByRole('button', { name: 'New preset' }).click();
      await page.getByRole('button', { name: /^Vertical short/ }).click();
      await expect(page.getByRole('region', { name: 'Vertical short preset' })).toBeVisible();
      await axe(page, 'presets builtin + new');
      await noOverflow(page);
    });

    test('polish tab matches its baseline', async ({ page }) => {
      const st = fakeState();
      st.presets.splice(1, 0, learnedPreset());
      st.polish.selection = {
        state: 'ok', ...polishRange({ preset: 'funny_short' }),
        reviews: [{ in: 300, out: 420, note: 'swap the meme' }],
        slots: [{ in: 1500, out: 1600, note: 'Fill this slot: Lisbon (“this is Lisbon”)', id: 'media_0007' }],
      };
      st.polish.suggestions = [{ id: 'zoom.down', text: 'Lower default zoom 1.25→1.15 for Funny short?', patch: { zoom: { scale: 1.15 } }, evidence: 3 }];
      await withDaemon(page, st);
      await page.goto('/#/tabs/edit');
      await page.getByRole('tab', { name: 'Polish' }).click();
      await expect(page.getByText('funny_short · v3')).toBeVisible();
      await page.getByRole('group', { name: 'Items in the range' }).getByRole('button', { name: /^zoom_0014/ }).click();
      await page.getByRole('textbox', { name: 'Polish request' }).fill('no zoom here, and make the captions bigger');
      await page.keyboard.press('Enter');
      await expect(page.getByRole('region', { name: 'Plan preview' })).toBeVisible();
      await expect(page).toHaveScreenshot(`polish-${width}.png`, { fullPage: true });
      await axe(page, 'polish');
      await noOverflow(page);
      await page.getByRole('button', { name: 'Apply as v4' }).click();
      await expect(page.getByText('Applied as v4')).toBeVisible();
      await axe(page, 'polish applied');
      await noOverflow(page);
    });

    test('polish empty state matches its baseline', async ({ page }) => {
      const st = fakeState();
      st.polish.selection = { state: 'offline' };
      await withDaemon(page, st);
      await page.goto('/#/tabs/edit');
      await page.getByRole('tab', { name: 'Polish' }).click();
      await expect(page.getByText('Nothing to polish')).toBeVisible();
      await expect(page).toHaveScreenshot(`polish-empty-${width}.png`, { fullPage: true });
      await axe(page, 'polish empty');
    });

    test('first run matches its baseline', async ({ page }) => {
      await withDaemon(page, firstRun(false));
      await page.goto('/#/tabs/edit');
      await expect(page.getByText('Can’t reach DaVinci Resolve')).toBeVisible();
      await expect(page).toHaveScreenshot(`firstrun-resolve-${width}.png`);
      await page.getByRole('button', { name: 'Keep going headless' }).click();
      await page.getByRole('button', { name: 'Continue' }).click();
      await page.getByRole('button', { name: 'Download 2.4 GB' }).click();
      await expect(page.getByText('Downloading', { exact: true })).toBeVisible();
      await expect(page).toHaveScreenshot(`firstrun-model-${width}.png`);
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

test('paused-while-live and build picker match their baselines', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 900 });
  const st = busyQueue();
  st.engine = { ...st.engine, paused: true, obs: { obs_running: true, streaming: true, recording: false } };
  await withDaemon(page, st);
  await page.goto('/#/tabs/edit');
  await page.getByRole('tab', { name: 'Jobs' }).click();
  await expect(page.getByText('OBS is streaming. Jobs pick up where they left off when you stop.')).toBeVisible();
  await expect(page).toHaveScreenshot('jobs-paused-360.png', { fullPage: true });
  await page.getByRole('button', { name: 'Build shorts' }).click();
  await expect(page.getByText('1. 65:27–66:05')).toBeVisible();
  await page.getByRole('button', { name: 'Build shorts' }).or(page.getByRole('button', { name: 'Close' })).first().scrollIntoViewIfNeeded();
  await expect(page).toHaveScreenshot('jobs-build-360.png', { fullPage: true });
  await axe(page, 'paused + build picker');
  await noOverflow(page);
});

test('twitch connect and new-job Twitch fields match their baselines', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 900 });
  await withDaemon(page, busyQueue());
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
  await page.getByRole('button', { name: 'Back' }).click();
  await page.getByRole('button', { name: 'Open Jobs' }).click();
  await page.getByRole('button', { name: 'New job' }).click();
  await page.getByRole('button', { name: 'Add Twitch link or chat' }).click();
  await expect(page.getByLabel('Chat replay file')).toBeVisible();
  await expect(page).toHaveScreenshot('jobs-newjob-twitch-360.png', { fullPage: true });
  await axe(page, 'new job twitch');
  await noOverflow(page);
});

test('engine-down screen matches its baseline', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 640 });
  await withDaemon(page, null);
  await page.goto('/');
  await expect(page.getByText('Can’t reach the engine')).toBeVisible();
  await expect(page).toHaveScreenshot('engine-down-360.png');
});

test('every screen passes axe (WCAG 2.1 AA)', async ({ page }) => {
  await page.goto('/#/gallery');
  await axe(page, 'gallery');

  await withDaemon(page, busyQueue());
  await page.goto('about:blank'); // a real load, so the fake engine is there
  await page.goto('/#/tabs/edit');
  await expect(page.getByRole('button', { name: 'Edit video' })).toBeVisible();
  await axe(page, 'new edit');
  await page.getByRole('tab', { name: 'Jobs' }).click();
  await expect(page.getByText('6 min left')).toBeVisible();
  await axe(page, 'jobs');
  await page.getByRole('button', { name: 'New job' }).click();
  await expect(page.getByText('RANKING STREAMERS.mp4', { exact: true })).toBeVisible();
  await axe(page, 'new job');
  await page.getByRole('button', { name: 'Back' }).click();
  await page.getByRole('button', { name: /^This Mac/ }).click();
  await expect(page.getByText('665 MB')).toBeVisible();
  await page.getByRole('button', { name: 'Clear', exact: true }).click();
  await page.getByRole('button', { name: 'Clear 665 MB' }).click();
  await axe(page, 'settings confirm');
});

test('first run passes axe at every step', async ({ page }) => {
  await withDaemon(page, firstRun(true));
  await page.goto('/');
  await expect(page.getByText('Scripting is on. Project: Stream edits')).toBeVisible();
  await axe(page, 'step 1');
  await page.getByRole('button', { name: 'Continue' }).click();
  await expect(page.getByText('Found 14 recordings here')).toBeVisible();
  await axe(page, 'step 2');
  await page.getByRole('button', { name: 'Continue' }).click();
  await expect(page.getByRole('button', { name: 'Download 2.4 GB' })).toBeVisible();
  await axe(page, 'step 3');
  await page.getByRole('button', { name: 'Skip for now' }).click();
  await expect(page.getByRole('button', { name: 'Use Vertical short' })).toBeVisible();
  await axe(page, 'preset');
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

test('tabs are keyboard operable with a visible focus ring', async ({ page }) => {
  await withDaemon(page, fakeState());
  await page.goto('/#/tabs/edit');
  await expect(page.getByRole('tab', { name: 'New edit' })).toBeVisible();
  await page.keyboard.press('Tab'); // back to Settings
  await page.keyboard.press('Tab'); // the selected tab
  const edit = page.getByRole('tab', { name: 'New edit' });
  await expect(edit).toBeFocused();
  const outline = await edit.evaluate((el) => getComputedStyle(el).outlineStyle);
  expect(outline).toBe('solid');
  await page.keyboard.press('ArrowRight');
  await page.keyboard.press('ArrowRight');
  await expect(page.getByRole('tab', { name: 'Clips' })).toHaveAttribute('aria-selected', 'true');
  await expect(page.getByText('No clips detected')).toBeVisible();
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
