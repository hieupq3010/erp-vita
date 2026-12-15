import type { RouteRecordRaw } from 'vue-router'

export const collabRoutes: RouteRecordRaw[] = [
  {
    path: '/vita/chat',
    component: () => import('./ChatView.vue'),
    meta: { module: 'mod_collab', requires: 'read', title: 'Chat nội bộ' },
  },
  {
    path: '/vita/chat/:kenh',
    component: () => import('./ChatView.vue'),
    meta: { module: 'mod_collab', requires: 'read', title: 'Chat nội bộ' },
  },
  {
    path: '/vita/meetings',
    component: () => import('./MeetingView.vue'),
    meta: { module: 'mod_collab', requires: 'read', title: 'Cuộc họp' },
  },
  {
    path: '/vita/calendar/new',
    component: () => import('./CreateMeetingView.vue'),
    meta: { module: 'mod_collab', requires: 'create', title: 'Tạo cuộc họp' },
  },
  {
    path: '/vita/calendar',
    component: () => import('./CalendarView.vue'),
    meta: { module: 'mod_collab', requires: 'read', title: 'Lịch dùng chung' },
  },
  {
    path: '/vita/knowledge',
    component: () => import('./KnowledgeView.vue'),
    meta: { module: 'mod_collab', requires: 'read', title: 'Tri thức nội bộ' },
  },
]
