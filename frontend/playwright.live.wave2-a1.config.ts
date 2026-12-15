import { defineConfig } from '@playwright/test'

// Wave 2 / Agent 1: kiểm chứng trên dev-live thật (API 8011 + Vite 5211). KHÔNG nằm trong verify_all/e2e mặc định.
// Chạy: cd frontend && BASE=http://127.0.0.1:5211 npx playwright test -c playwright.live.wave2-a1.config.ts
export default defineConfig({
  testDir: 'e2e',
  testMatch: /live-wave2-a1\.spec\.ts$/,
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 5 * 60 * 1000,
  reporter: [['list']],
  use: {
    baseURL: process.env['BASE'] ?? 'http://127.0.0.1:5211',
    channel: process.env['PW_CHANNEL'] ?? 'chrome',
    viewport: { width: 1440, height: 900 },
  },
})
