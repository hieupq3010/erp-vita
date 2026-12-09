import type { RouteRecordRaw } from 'vue-router'

export const projectsRoutes: RouteRecordRaw[] = [
  {
    path: '/vita/projects',
    component: () => import('./ProjectBoardView.vue'),
    meta: { module: 'mod_projects', requires: 'read', title: 'Bảng việc (Kanban, Lịch)' },
  },
  {
    path: '/vita/projects/board',
    component: () => import('./ProjectBoardView.vue'),
    meta: { module: 'mod_projects', requires: 'read', title: 'Bảng việc (Kanban, Lịch)' },
  },
  {
    path: '/vita/projects/list',
    component: () => import('./WorkItemListView.vue'),
    meta: { module: 'mod_projects', requires: 'read', title: 'Danh sách việc' },
  },
  {
    path: '/vita/projects/portfolio',
    component: () => import('./ProjectListView.vue'),
    meta: { module: 'mod_projects', requires: 'read', title: 'Danh mục dự án' },
  },
  {
    path: '/vita/projects/new',
    component: () => import('./ProjectCreateView.vue'),
    meta: { module: 'mod_projects', requires: 'create', title: 'Tạo dự án' },
  },
  {
    path: '/vita/projects/task/new',
    component: () => import('./TaskCreateView.vue'),
    meta: { module: 'mod_projects', requires: 'create', title: 'Tạo việc' },
  },
  {
    path: '/vita/projects/task/:name',
    component: () => import('./TaskDetailView.vue'),
    meta: { module: 'mod_projects', requires: 'read', title: 'Chi tiết việc' },
  },
  {
    path: '/vita/projects/:name',
    component: () => import('./ProjectDetailView.vue'),
    meta: { module: 'mod_projects', requires: 'read', title: 'Chi tiết dự án' },
  },
]
