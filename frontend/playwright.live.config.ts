import { defineConfig } from '@playwright/test'

// Kiểm chứng toàn diện trên dev-live thật (API 8010 + Vite 5210). KHÔNG nằm trong verify_all/e2e mặc định.
// Chạy: cd frontend && BASE=http://127.0.0.1:5210 npx playwright test -c playwright.live.config.ts
export default defineConfig({
  testDir: 'e2e',
  testMatch: /live-(full-verification|kanban-dnd|shell-icons|wave3-ui|g072|push|integrations|gapK|gapJ|gapL|gapM|wave2-a3)\.spec\.ts$/,
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 15 * 60 * 1000,
  reporter: [['list']],
  use: {
    baseURL: process.env['BASE'] ?? 'http://127.0.0.1:5210',
    channel: process.env['PW_CHANNEL'] ?? 'chrome',
    viewport: { width: 1440, height: 900 },
  },
})
