import vue from '@vitejs/plugin-vue'
import { defineConfig, type Plugin } from 'vite'

/** Dev server cho harness E2E: mọi đường dẫn /vita/* trả parity-harness.html (SPA fallback), không đụng vite.config.ts. */
function harnessFallback(): Plugin {
  return {
    name: 'parity-harness-fallback',
    configureServer(server) {
      server.middlewares.use((req, _res, next) => {
        if (req.url !== undefined && /^\/vita(\/|\?|$)/.test(req.url)) req.url = '/parity-harness.html'
        next()
      })
    },
  }
}

export default defineConfig({ plugins: [vue(), harnessFallback()], base: '/' })
