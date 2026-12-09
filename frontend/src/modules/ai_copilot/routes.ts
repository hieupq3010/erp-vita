import type { RouteRecordRaw } from 'vue-router'

const MODULE = 'mod_ai_copilot'

export const ai_copilotRoutes: RouteRecordRaw[] = [
  {
    path: '/vita/ai',
    component: () => import('./AiSettingsView.vue'),
    meta: { module: MODULE, requires: 'read', title: 'Cấu hình AI' },
  },
]
