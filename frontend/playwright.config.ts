import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: 'tests/e2e',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  use: { baseURL: 'http://127.0.0.1:5199', channel: process.env['PW_CHANNEL'] ?? 'msedge' },
  webServer: {
    command: 'npx vite --port 5199 --host 127.0.0.1 --strictPort',
    url: 'http://127.0.0.1:5199',
    reuseExistingServer: false,
    env: { VITE_MOCK: '1' },
    timeout: 60000,
  },
})
