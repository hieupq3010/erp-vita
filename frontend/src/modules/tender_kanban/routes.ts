import type { RouteRecordRaw } from 'vue-router'

export const tender_kanbanRoutes: RouteRecordRaw[] = [
  {
    path: '/vita/tender/kanban',
    component: () => import('./ThauKanbanView.vue'),
    meta: { module: 'mod_tender_kanban', requires: 'read', title: 'Kanban gói thầu' },
  },
  {
    path: '/vita/tender/kanban/:name',
    component: () => import('./TenderDetailView.vue'),
    meta: { module: 'mod_tender_kanban', requires: 'read', title: 'Hồ sơ gói thầu' },
  },
]
