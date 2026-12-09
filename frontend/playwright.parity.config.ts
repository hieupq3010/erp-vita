import { defineConfig } from '@playwright/test'

// E2E riêng cho module parity: vite dev (KHÔNG bật VITE_MOCK) phục vụ parity-harness.html; backend giả qua page.route (tests/e2e/parity_mock.ts).
export default defineConfig({
  testDir: 'tests/e2e',
  testMatch: /parity_.*\.spec\.ts$/,
  fullyParallel: false,
  workers: 1,
  retries: 0,
  use: { baseURL: 'http://127.0.0.1:5198', channel: process.env['PW_CHANNEL'] ?? 'msedge' },
  webServer: {
    command: 'npx vite --config vite.parity.config.ts --port 5198 --host 127.0.0.1 --strictPort',
    url: 'http://127.0.0.1:5198/parity-harness.html',
    reuseExistingServer: false,
    timeout: 60000,
  },
})
