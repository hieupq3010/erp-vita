import type { RouteRecordRaw } from 'vue-router'

const MODULE = 'mod_hrm_comp'

export const hrm_compRoutes: RouteRecordRaw[] = [
  {
    path: '/vita/hrm-comp/timesheet',
    component: () => import('./TimesheetView.vue'),
    meta: { module: MODULE, requires: 'read', title: 'Bảng công' },
  },
  {
    path: '/vita/hrm-comp/comp',
    component: () => import('./CompView.vue'),
    meta: { module: MODULE, requires: 'read', title: 'Lương thưởng' },
  },
  {
    path: '/vita/hrm-comp/policy',
    component: () => import('./PolicyView.vue'),
    meta: { module: MODULE, requires: 'read', title: 'Chính sách nội bộ' },
  },
]
