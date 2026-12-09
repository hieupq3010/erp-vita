import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vite'

// Giữ kiểu nvm_web: build vào public của app Frappe, manifest để server biết tên file có hash.
// Dev server (npm run dev, Playwright mock) chạy base '/'; chỉ bản build production dùng đường dẫn assets của Frappe.
// VITA_BASE vẫn ghi đè được ở cả hai chế độ.
// Cho phép chạy dev-live ở cổng khác: VITE_API_TARGET=http://127.0.0.1:8103
const apiTarget = (globalThis as { process?: { env?: Record<string, string | undefined> } }).process?.env?.['VITE_API_TARGET'] ?? 'http://127.0.0.1:8000'

export default defineConfig(({ command }) => ({
  plugins: [vue()],
  base: process.env['VITA_BASE'] ?? (command === 'build' ? '/assets/vita_erp/vita/' : '/'),
  build: {
    outDir: '../backend/apps/vita_erp/vita_erp/public/vita',
    emptyOutDir: true,
    manifest: true,
  },
  // Dev: SPA ở 127.0.0.1:5200, API/asset do Frappe ở 127.0.0.1:8000 (proxy giữ cookie phiên, cùng origin).
  server: {
    host: '127.0.0.1',
    port: 5200,
    strictPort: true,
    proxy: {
      '/api': { target: apiTarget, changeOrigin: true },
      '/assets': { target: apiTarget, changeOrigin: true },
      '/files': { target: apiTarget, changeOrigin: true },
    },
  },
  test: { include: ['tests/unit/**/*.test.ts', 'src/__tests__/**/*.test.ts'] },
})) as import('vite').UserConfigFn
