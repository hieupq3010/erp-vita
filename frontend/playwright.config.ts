import { defineConfig } from '@playwright/test'

// E2E_MODE=mock (mặc định): dựng vite dev với dữ liệu giả. E2E_MODE=live: chạy vào site thật qua E2E_BASE_URL, không bật mock.
const live = process.env['E2E_MODE'] === 'live'
const liveUrl = process.env['E2E_BASE_URL'] ?? ''
if (live && !liveUrl) throw new Error('E2E_MODE=live cần E2E_BASE_URL')

export default defineConfig({
  testDir: 'tests/e2e',
  fullyParallel: false,
  workers: 1,
  retries: process.env['CI'] ? 1 : 0,
  // Chế độ live chỉ chạy spec live; chế độ mock bỏ qua spec live.
  // spec parity_* chạy bằng playwright.parity.config.ts (harness riêng, bước kế trong verify_all)
  testMatch: live ? /live\.smoke\.spec\.ts/ : /^(?!.*(live\.smoke|parity_)).*\.spec\.ts$/,
  use: { baseURL: live ? liveUrl : 'http://127.0.0.1:5199', channel: process.env['PW_CHANNEL'] ?? 'msedge' },
  ...(live
    ? {}
    : {
        webServer: {
          command: 'npx vite --port 5199 --host 127.0.0.1 --strictPort',
          url: 'http://127.0.0.1:5199',
          reuseExistingServer: false,
          env: { VITE_E2E_MOCK: '1' },
          timeout: 60000,
        },
      }),
})
