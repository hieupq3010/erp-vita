import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vite'

// Giữ kiểu nvm_web: build vào public của app Frappe, manifest để server biết tên file có hash.
// Dev server (npm run dev, Playwright mock) chạy base '/'; chỉ bản build production dùng đường dẫn assets của Frappe.
// VITA_BASE vẫn ghi đè được ở cả hai chế độ.
export default defineConfig(({ command }) => ({
  plugins: [vue()],
  base: process.env['VITA_BASE'] ?? (command === 'build' ? '/assets/vita_erp/vita/' : '/'),
  build: {
    outDir: '../backend/apps/vita_erp/vita_erp/public/vita',
    emptyOutDir: true,
    manifest: true,
  },
  test: { include: ['tests/unit/**/*.test.ts', 'src/__tests__/**/*.test.ts'] },
})) as import('vite').UserConfigFn
