import { defineConfig } from '@playwright/test';

// Uses the installed Google Chrome (channel) instead of downloading Playwright's browsers.
export default defineConfig({
  testDir: 'e2e',
  fullyParallel: true,
  workers: 4,
  snapshotPathTemplate: '{testDir}/__screenshots__/{testFilePath}/{arg}{ext}',
  expect: { toHaveScreenshot: { maxDiffPixels: 50, animations: 'disabled' } },
  use: { baseURL: 'http://127.0.0.1:5179', channel: 'chrome', colorScheme: 'dark', deviceScaleFactor: 1 },
  webServer: { command: 'pnpm exec vite preview --host 127.0.0.1', url: 'http://127.0.0.1:5179', reuseExistingServer: true },
  reporter: [['list']],
});
