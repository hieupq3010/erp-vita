import { defineConfig } from '@playwright/test'

// Wave 2 / Agent 2 (Việc, Dự án, Lịch, Họp) trên dev-live riêng: API 8012 (VITA_DEV_LIVE_DIR=.local/a2) + Vite 5212.
// Chạy: cd frontend && BASE=http://127.0.0.1:5212 USERS_FILE=../.local/a2/dev_users.json npx playwright test -c playwright.live.a2.config.ts
export default defineConfig({
  testDir: 'e2e',
  testMatch: /live-wave2-a2\.spec\.ts$/,
  fullyParallel: false,
  workers: 1,
  retries: 0,
  outputDir: '../.local/a2/pw-out',
  timeout: 90 * 1000,
  expect: { timeout: 10_000 },
  reporter: [['list']],
  use: {
    baseURL: process.env['BASE'] ?? 'http://127.0.0.1:5212',
    channel: process.env['PW_CHANNEL'] ?? 'chrome',
    viewport: { width: 1440, height: 900 },
    acceptDownloads: true,
  },
})
