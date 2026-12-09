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
  {
    path: '/vita/projects/my',
    component: () => import('./MyTasksView.vue'),
    meta: { module: 'mod_projects', requires: 'read', title: 'Việc của tôi' },
  },
  {
    path: '/vita/projects/new',
    component: () => import('./TaskCreateView.vue'),
    meta: { module: 'mod_projects', requires: 'read', title: 'Tạo việc' },
  },
  {
    path: '/vita/projects/task/:name',
    component: () => import('./WorkTaskDetailView.vue'),
    meta: { module: 'mod_projects', requires: 'read', title: 'Chi tiết việc' },
  },
  {
    path: '/vita/projects/recurring',
    component: () => import('./RecurringTasksView.vue'),
    meta: { module: 'mod_projects', requires: 'read', title: 'Việc lặp lại' },
  },
  {
    path: '/vita/projects/digest',
    component: () => import('./DigestView.vue'),
    meta: { module: 'mod_projects', requires: 'read', title: 'Bản tin việc 07:00' },
  },
]
