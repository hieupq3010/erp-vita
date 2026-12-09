import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vite'

// Giữ kiểu nvm_web: build vào public của app Frappe, manifest để server biết tên file có hash.
export default defineConfig({
  plugins: [vue()],
  base: process.env['VITA_BASE'] ?? '/',
  build: {
    outDir: '../backend/apps/vita_erp/vita_erp/public/vita',
    emptyOutDir: true,
    manifest: true,
    cssCodeSplit: false,
  },
  test: { include: ['tests/unit/**/*.test.ts'] },
} as import('vite').UserConfig)
