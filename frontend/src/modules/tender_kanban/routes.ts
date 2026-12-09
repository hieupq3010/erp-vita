import type { RouteRecordRaw } from 'vue-router'

export const tender_kanbanRoutes: RouteRecordRaw[] = [
  {
    path: '/vita/tender/kanban',
    component: () => import('./ThauKanbanView.vue'),
    meta: { module: 'mod_tender_kanban', requires: 'read', title: 'Kanban gói thầu' },
  },
]
