import type { RouteRecordRaw } from 'vue-router'

/** Route của app Nhân sự dưới /vita/hrm/*; mỗi màn gọi API thật, quyền kiểm ở server rồi guard FE phản chiếu. */
const r = (path: string, module: string, title: string, component: NonNullable<RouteRecordRaw['component']>, requires = 'read'): RouteRecordRaw => ({
  path,
  component,
  meta: { module, requires, title },
})

export const hrmRoutes: RouteRecordRaw[] = [
  { path: '/vita/hrm', redirect: '/vita/hrm/my-day' },
  r('/vita/hrm/my-day', 'mod_hrm', 'Ngày của tôi', () => import('../modules/hrm/MyDayView.vue')),
  r('/vita/hrm/my-timesheet', 'mod_hrm_comp', 'Chấm công của tôi', () => import('../modules/hrm_comp/MyTimesheetView.vue')),
  r('/vita/hrm/announcements', 'mod_hrm_comp', 'Thông báo nội bộ', () => import('../modules/hrm_comp/AnnouncementsView.vue')),
  r('/vita/hrm/directory', 'mod_hrm', 'Danh bạ nhân sự', () => import('../modules/hrm/DirectoryView.vue')),
  r('/vita/hrm/org', 'mod_hrm', 'Sơ đồ tổ chức', () => import('../modules/hrm/OrgChartView.vue')),
  r('/vita/hrm/timesheet', 'mod_hrm_comp', 'Bảng công tháng', () => import('../modules/hrm_comp/TimesheetMatrixView.vue')),
  r('/vita/hrm/leave', 'mod_hrm', 'Nghỉ phép & Quỹ phép', () => import('../modules/hrm/LeaveView.vue')),
  r('/vita/hrm/profile', 'mod_hrm', 'Hồ sơ của tôi', () => import('../modules/hrm/EmployeeProfileView.vue')),
  r('/vita/hrm/profile/:id', 'mod_hrm', 'Hồ sơ nhân viên', () => import('../modules/hrm/EmployeeProfileView.vue')),
  r('/vita/hrm/leave-requests', 'mod_hrm', 'Đơn từ (nghỉ phép, công tác)', () => import('../modules/hrm/LeaveRequestsView.vue')),
  r('/vita/hrm/leave-requests/:name', 'mod_hrm', 'Chi tiết đơn', () => import('../modules/hrm/LeaveRequestDetailView.vue')),
  r('/vita/hrm/requests', 'mod_hrm', 'Phiếu duyệt công tác', () => import('../modules/hrm/RequestsView.vue')),
  r('/vita/hrm/attendance-config', 'mod_hrm', 'Cấu hình chấm công', () => import('../modules/hrm/AttendanceConfigView.vue'), 'manage_config'),
  r('/vita/hrm/contracts', 'mod_hrm', 'Hợp đồng lao động', () => import('../modules/hrm/ContractsView.vue')),
  r('/vita/hrm/pay', 'mod_hrm_comp', 'Lương & Chính sách', () => import('../modules/hrm_comp/PayPolicyView.vue')),
  r('/vita/hrm/policy-admin', 'mod_hrm_comp', 'Soạn và theo dõi chính sách', () => import('../modules/hrm_comp/PolicyAdminView.vue'), 'create'),
  r('/vita/hrm/pay-rules', 'mod_hrm_comp', 'Quy tắc lương thưởng', () => import('../modules/hrm_comp/RuleConfigView.vue'), 'view_cost_margin'),
]
