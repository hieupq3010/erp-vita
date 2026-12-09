import type { RouteRecordRaw } from 'vue-router'

export const projectsRoutes: RouteRecordRaw[] = [
  {
    path: '/vita/projects',
    component: () => import('./ProjectBoardView.vue'),
    meta: { module: 'mod_projects', requires: 'read', title: 'Bảng việc (Kanban, Lịch)' },
  },
  {
    path: '/vita/projects/list',
    component: () => import('./WorkItemListView.vue'),
    meta: { module: 'mod_projects', requires: 'read', title: 'Danh sách việc' },
  },
]
