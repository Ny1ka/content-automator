import { expect, test, type Page } from '@playwright/test';
import { ASKED, NOW, UNDERSTOOD, fakeState, learnedPreset, mockupChats, result, say, thread, work, worked, type FakeState } from '../tests/fakeDaemon';
import { axe, macHost, noOverflow, withDaemon } from './helpers';

test.use({ locale: 'en-US', timezoneId: 'UTC' });

/** A small picture, so the result has something to show. */
const PICTURE =
  'data:image/svg+xml,' +
  encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="180" height="320"><rect width="180" height="320" fill="#9ec5dc"/><rect y="190" width="180" height="130" fill="#b89b5e"/><circle cx="90" cy="80" r="40" fill="#8a5a3c"/></svg>');

function chats(): FakeState {
  const st = fakeState({ chats: mockupChats() });
  st.presets.push(learnedPreset());
  st.settings.default_preset = 'funny_short';
  for (const m of st.chats[0]!.messages) for (const p of m.parts) if (p.type === 'result' && p.view) p.view.thumbnail = PICTURE;
  return st;
}

function working(over: Parameters<typeof work>[0] = {}): FakeState {
  const st = chats();
  st.chats.unshift(thread('w', ASKED, [say('user', [ASKED]), say('editor', [UNDERSTOOD, work(over)])], { working: true }));
  return st;
}

const home = (page: Page) => expect(page.getByRole('heading', { name: 'What do you want to edit?' })).toBeVisible();

for (const width of [320, 380, 560]) {
  test(`the chat over Resolve, ${width} wide`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    await withDaemon(page, chats(), { tall: false });
    await macHost(page, { mode: 'attached', minimized: false, width });
    await page.goto('/#/window');
    await home(page);
    await expect(page.getByRole('button', { name: 'View all (5)' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Style: Funny short' })).toBeVisible();
    await expect(page).toHaveScreenshot(`chat-home-${width}.png`);
    await axe(page, 'home');
    await noOverflow(page);
    await page.getByRole('button', { name: /bot beat me/ }).click();
    await expect(page.getByRole('button', { name: 'Open in Resolve' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Use 48:12 instead' })).toBeInViewport();
    await expect(page).toHaveScreenshot(`chat-done-${width}.png`);
    await axe(page, 'done');
    await noOverflow(page);
  });
}

test('working, with every step, and a second line to send', async ({ page }) => {
  await page.setViewportSize({ width: 380, height: 800 });
  await withDaemon(page, working(), { tall: false });
  await macHost(page, { mode: 'attached', minimized: false, width: 380 });
  await page.goto('/#/window');
  await page.getByRole('button', { name: /a 60 second short/ }).click();
  await page.getByRole('button', { name: /Finding where you lose to the bot/ }).click();
  await expect(page.getByText('Checking it matches the style')).toBeVisible();
  await expect(page).toHaveScreenshot('chat-working-380.png');
  await axe(page, 'working');
});

for (const scheme of ['dark', 'light'] as const) {
  test(`free at its smallest: every state fits and reads (${scheme})`, async ({ page }) => {
    await page.setViewportSize({ width: 320, height: 420 });
    await page.emulateMedia({ colorScheme: scheme });
    const st = working({ paused: true, eta: '' });
    st.resolve = { state: 'offline' };
    st.engine = { ...st.engine, paused: true, reason: 'live' };
    st.chats.push(
      thread('q', 'the ranked game', [say('user', ['a short of the game']), say('editor', [{ type: 'text', text: 'Which one do you mean?', options: ['The bot game', 'The ranked game'] }])]),
      thread('f', 'broken', [say('user', ['a short']), say('editor', [{ type: 'text', text: 'I couldn’t finish that: the disk is full. Your videos and earlier edits are safe.', actions: [{ id: 'retry', label: 'Try again' }] }])]),
    );
    await withDaemon(page, st, { tall: false });
    await macHost(page, { mode: 'free', minimized: false, width: 320 });
    await page.goto('/#/window');
    await home(page);
    await expect(page).toHaveScreenshot(`chat-free-home-${scheme}.png`);
    const states: [RegExp, string][] = [[/bot beat me/, 'done'], [/a 60 second short/, 'paused'], [/the ranked game/, 'asked'], [/broken/, 'failed']];
    for (const [name, label] of states) {
      await page.getByRole('button', { name: /View all/ }).click();
      await page.getByRole('button', { name }).click();
      await expect(page.getByRole('log')).toContainText(/\w/);
      if (label === 'done') await expect(page.getByRole('button', { name: 'Play' }).first()).toBeVisible();
      if (label === 'paused') await expect(page.getByText('Paused while you’re live')).toBeVisible();
      await expect(page).toHaveScreenshot(`chat-free-${label}-${scheme}.png`);
      await axe(page, `${label} ${scheme}`);
      await noOverflow(page);
      await page.getByRole('button', { name: 'Back' }).click();
      await home(page);
    }
  });
}

test('things added to a message, and both menus', async ({ page }) => {
  await page.setViewportSize({ width: 380, height: 600 });
  await withDaemon(page, chats(), { tall: false });
  await macHost(page, { mode: 'attached', minimized: false, width: 380 });
  await page.goto('/#/window');
  await home(page);
  await page.getByRole('button', { name: 'Add', exact: true }).click();
  await expect(page.getByRole('menuitem', { name: 'Add footage' })).toBeFocused();
  await expect(page).toHaveScreenshot('chat-menu-380.png');
  await axe(page, 'plus menu');
  await page.keyboard.press('Escape');
  const paste = (text: string) =>
    page.getByRole('textbox', { name: 'Message the editor' }).evaluate((el, value) => {
      const data = new DataTransfer();
      data.setData('text', value);
      el.dispatchEvent(new ClipboardEvent('paste', { clipboardData: data, bubbles: true, cancelable: true }));
    }, text);
  await paste('/Users/me/Movies/2026-12-20 stream.mp4');
  await paste('https://www.youtube.com/watch?v=dQw4w9WgXcQ');
  await page.getByRole('textbox', { name: 'Message the editor' }).fill('a short of the raid, like this\nbig captions');
  await page.getByRole('button', { name: 'Style: Funny short' }).click();
  await expect(page.getByRole('menuitemradio', { name: 'No style' })).toBeVisible();
  await expect(page).toHaveScreenshot('chat-added-380.png');
  await axe(page, 'added');
});

test('the whole way with the keyboard: write, send, stop, go back', async ({ page }) => {
  await page.setViewportSize({ width: 380, height: 700 });
  const st = fakeState();
  await withDaemon(page, st, { tall: false });
  await page.goto('/#/window');
  await home(page);
  await expect(page.getByRole('textbox', { name: 'Message the editor' })).toBeFocused();
  await page.keyboard.type('a short of the raid');
  await page.keyboard.press('Shift+Enter');
  await page.keyboard.type('no music');
  await page.keyboard.press('Enter');
  await expect(page.getByText('Thinking')).toBeVisible();
  expect(st.calls.find((c) => c.method === 'chat.send')?.params.text).toBe('a short of the raid\nno music');
  await page.keyboard.press('Shift+Tab'); // the style menu
  await expect(page.getByRole('button', { name: /^Style:/ })).toBeFocused();
  await page.keyboard.press('Shift+Tab'); // the conversation scrolls with the arrow keys
  await expect(page.getByRole('log')).toBeFocused();
  await page.keyboard.press('Shift+Tab');
  await page.keyboard.press('Shift+Tab');
  await page.keyboard.press('Shift+Tab');
  await expect(page.getByRole('button', { name: 'Back' })).toBeFocused();
  await page.keyboard.press('Enter');
  await home(page);
});

test('a long chat opens at the end, follows new replies, and stays put once you scroll up', async ({ page }) => {
  await page.setViewportSize({ width: 380, height: 600 });
  const many = Array.from({ length: 30 }, (_, i) => say(i % 2 ? 'editor' : 'user', [`Line ${i} of a long chat that goes on for a while.`]));
  const st = fakeState({ chats: [thread('t1', 'Long one', many)] });
  const push = await withDaemon(page, st, { tall: false });
  await page.goto('/#/window');
  await page.getByRole('button', { name: /Long one/ }).click();
  await expect(page.getByText('Line 29 of')).toBeInViewport();
  const reply = (text: string) => push('chat.event', { thread: 't1', type: 'message', message: { ...say('editor', [text], NOW + 7200), thread: 't1' } });
  reply('The first new reply.');
  await expect(page.getByRole('log')).toContainText('The first new reply.');
  await expect(page.locator('.ca-word', { hasText: 'reply.' }).last()).toBeInViewport();
  await page.getByText('Line 10 of').scrollIntoViewIfNeeded();
  await expect(page.getByText('Line 10 of')).toBeInViewport();
  reply('The second new reply.');
  await expect(page.getByRole('log')).toContainText('The second new reply.');
  await expect(page.getByText('Line 10 of')).toBeInViewport();
});

test('nothing in the chat moves under Reduce Motion', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  const st = working();
  const push = await withDaemon(page, st, { tall: false });
  await page.goto('/#/window');
  await page.getByRole('button', { name: /a 60 second short/ }).click();
  push('chat.event', { thread: 'w', type: 'message', message: { ...say('editor', ['Done. It is ready.', result(), worked()], NOW + 7200), thread: 'w' } });
  await expect(page.locator('.ca-word').first()).toBeVisible();
  const moving = await page.evaluate(() => document.getAnimations().length);
  expect(moving).toBe(0);
});
