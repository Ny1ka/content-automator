import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';

const WIDTHS = [360, 560] as const;

for (const width of WIDTHS) {
  test.describe(`at ${width}px`, () => {
    test.use({ viewport: { width, height: 900 } });

    test('gallery matches its baseline', async ({ page }) => {
      await page.goto('/#/gallery');
      await expect(page.getByRole('heading', { name: 'Components' })).toBeVisible();
      await expect(page).toHaveScreenshot(`gallery-${width}.png`, { fullPage: true });
    });

    test('shell matches its baseline', async ({ page }) => {
      await page.goto('/');
      await expect(page.getByRole('tablist')).toBeVisible();
      await expect(page).toHaveScreenshot(`shell-${width}.png`);
    });

    test('gallery has no horizontal overflow', async ({ page }) => {
      await page.goto('/#/gallery');
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      expect(overflow).toBeLessThanOrEqual(0);
    });
  });
}

test('gallery and shell pass axe (WCAG 2.1 AA)', async ({ page }) => {
  for (const url of ['/#/gallery', '/']) {
    await page.goto(url);
    // Rejected clip cards are dimmed to 55% by the design system; see design/proposals/ClipCard-rejected-contrast.md.
    const res = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
      .exclude('.ca-clip.is-rejected')
      .analyze();
    expect(res.violations.map((v) => `${url} ${v.id}: ${v.nodes.length} nodes`)).toEqual([]);
  }
});

test('tabs are keyboard operable with a visible focus ring', async ({ page }) => {
  await page.goto('/');
  await page.keyboard.press('Tab'); // settings button in the header
  await page.keyboard.press('Tab'); // the selected tab
  const jobs = page.getByRole('tab', { name: 'Jobs' });
  await expect(jobs).toBeFocused();
  const outline = await jobs.evaluate((el) => getComputedStyle(el).outlineStyle);
  expect(outline).toBe('solid');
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

test('the built panel loads from file:// like the Resolve plugin does', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(String(e)));
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
  const { pathToFileURL } = await import('node:url');
  const { resolve } = await import('node:path');
  await page.goto(pathToFileURL(resolve('dist/index.html')).href);
  await expect(page.getByRole('tablist')).toBeVisible();
  expect(errors).toEqual([]);
});
